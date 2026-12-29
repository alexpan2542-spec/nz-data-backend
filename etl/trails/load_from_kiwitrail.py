"""Copy KiwiTrail's data from the old app's kiwi_* tables into the trail_* tables.

Usage (first restore the Droplet's dump into a local database, see etl/README.md):
    .venv/bin/python -m etl.trails.load_from_kiwitrail
    KIWITRAIL_DSN="dbname=other" .venv/bin/python -m etl.trails.load_from_kiwitrail

A one-off move (step 8). The newest KiwiTrail data is on the Droplet (later work was
done there; the kiwi_* tables in the local `postgres` database are older). Its dump
is restored into the local database `kiwitrail_live`, and copied from there. Step 9
ports KiwiTrail's import scripts, so the tables can then be rebuilt from the
original sources instead.

How:
- COPY in PostgreSQL's binary format, streamed from one database to the other: fast,
  and every value (geometry included) arrives exactly as it was.
- The old ids are kept, so the API's URLs (e.g. /tracks/{id}) don't change. After the
  copy each id counter is moved past the highest id, so new rows get fresh ids.
- All tables in one transaction: the trail_* tables are filled completely or not at all.
- Safe to run again: it empties the trail_* tables first.
"""

import os

import psycopg

from etl.common import connect

SOURCE_DSN = os.environ.get("KIWITRAIL_DSN", "dbname=kiwitrail_live")

# Old table -> new table. Parents before children (routes and 3D lines point to
# tracks), so the foreign keys hold while loading. Only the columns of the new table
# are copied (so the unused kiwi_track_route.elevation_profile_2 is left behind).
TABLES = {
    "kiwi_tracks": "trail_tracks",
    "kiwi_tracks_all": "trail_tracks_all",
    "kiwi_track_route": "trail_track_route",
    "kiwi_track_3d": "trail_track_3d",
    "kiwi_huts": "trail_huts",
    "kiwi_campsites": "trail_campsites",
    "kiwi_nz_gazetteer": "trail_nz_gazetteer",
    "kiwi_osm_facilities": "trail_osm_facilities",
    "kiwi_regional_boundaries": "trail_regional_boundaries",
    "kiwi_weather_station": "trail_weather_station",
    "kiwi_nz_8m_dem": "trail_nz_8m_dem",
}


def columns(conn: psycopg.Connection, table: str) -> list[str]:
    rows = conn.execute(
        """
        SELECT column_name FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = %s
        ORDER BY ordinal_position
        """,
        (table,),
    ).fetchall()
    return [r[0] for r in rows]


def copy_table(src: psycopg.Connection, dst: psycopg.Connection, old: str, new: str) -> int:
    """Stream one table across; returns the number of rows in the new table."""
    cols = columns(dst, new)
    missing = set(cols) - set(columns(src, old))
    if missing:
        raise SystemExit(f"{old} has no column(s) {sorted(missing)} for {new}")

    col_list = ", ".join(cols)
    with (
        src.cursor().copy(f"COPY (SELECT {col_list} FROM {old}) TO STDOUT (FORMAT BINARY)") as out,
        dst.cursor().copy(f"COPY {new} ({col_list}) FROM STDIN (FORMAT BINARY)") as into,
    ):
        for chunk in out:
            into.write(chunk)

    return dst.execute(f"SELECT count(*) FROM {new}").fetchone()[0]


def move_id_counter(dst: psycopg.Connection, table: str) -> None:
    """Identity columns don't notice rows inserted with explicit ids: set the counter."""
    if "id" not in columns(dst, table):
        return  # trail_track_3d: its key is (track_id, route_no)
    dst.execute(
        f"""
        SELECT setval(pg_get_serial_sequence('{table}', 'id'),
                      coalesce(max(id), 0) + 1, false)
        FROM {table}
        """
    )


def main() -> None:
    with psycopg.connect(SOURCE_DSN) as src, connect() as dst:
        dst.execute(f"TRUNCATE {', '.join(TABLES.values())} CASCADE")
        for old, new in TABLES.items():
            old_count = src.execute(f"SELECT count(*) FROM {old}").fetchone()[0]
            new_count = copy_table(src, dst, old, new)
            if new_count != old_count:
                raise SystemExit(f"{new}: {new_count} rows, but {old} has {old_count}")
            move_id_counter(dst, new)
            print(f"{old:26} -> {new:27} {new_count:>7,} rows")
        # Fresh statistics, so the query planner uses the new indexes well
        for new in TABLES.values():
            dst.execute(f"ANALYZE {new}")


if __name__ == "__main__":
    main()
