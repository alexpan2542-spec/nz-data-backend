"""Build area_boundaries (districts + suburbs) and area_suburb_sa2.

Usage:
    .venv/bin/python -m etl.areas.import_boundaries \\
        data/raw/statsnz-territorial-authority-2025-SHP.zip

The file is Stats NZ "Territorial Authority <year>", as a GeoPackage, Shapefile, or a
.zip that holds one of those. The full version includes sea (Auckland: 16,156 km2, of
which 4,940 km2 is land), so geom keeps the legal boundary and geom_display is built
from the district's land suburbs.

What it does (one transaction: if anything fails, nothing changes):
  1. districts: the 67 councils ("Hamilton City", "Waipa District") from the file.
  2. suburbs:   for now, the SA2 2019 areas already in area_sa2 (water areas left out;
                "Hillcrest West (Hamilton City)" -> "Hillcrest West"). Later these can
                be replaced by LINZ "NZ Suburbs and Localities".
  3. parent_id: each suburb -> the district that holds most of it (by overlap).
  4. area_suburb_sa2: each suburb -> its SA2 for rent (share 1.0: the same area for now).

Run import_sa2 first. Safe to run again (upsert; areas no longer in the sources are
removed).
"""

import re
import sys

import psycopg

from etl.common import connect, gdal_path, ogr_load, update_data_source

STAGING = "_stg_ta"
OUTSIDE_TA_CODE = "999"  # "Area Outside Territorial Authority" (e.g. offshore islands)
EXPECTED_DISTRICTS = range(60, 71)  # NZ has 67 councils; stop if the file looks wrong
SA2_VERSION = "SA2 2019"
WATER = "^(Inland water|Inlet|Oceanic)"


def find_columns(conn: psycopg.Connection) -> tuple[str, str, str]:
    """Stats NZ names the columns after the year, e.g. TA2025_V1_00 (code) and
    TA2025_V1_00_NAME. A Shapefile cuts names to 10 characters, so there they are
    TA2025_V1_ (code) and TA2025_V_1 (name with macrons). Find them, so a newer year
    or format works without code changes. Returns (code column, name column, version)."""
    columns = [
        r[0]
        for r in conn.execute(
            """SELECT column_name FROM information_schema.columns
               WHERE table_schema = 'public' AND table_name = %s""",
            (STAGING,),
        )
    ]
    code = next((c for c in columns if re.fullmatch(r"ta\d{4}_v1_(00)?", c, re.I)), None)
    name = next((c for c in columns if re.fullmatch(r"ta\d{4}_v(1_00_name|_1)", c, re.I)), None)
    if not code or not name:
        sys.exit(f"Can't find the TA code/name columns. Columns in the file: {columns}")
    year = re.search(r"\d{4}", code)[0]
    print(f"Using columns {code} (code) and {name} (name): Territorial Authority {year}")
    return code, name, f"TA {year}"


def main(path: str) -> None:
    ogr_load(gdal_path(path, (".gpkg", ".shp")), STAGING, "-lco", "FID=ogc_fid")

    with connect() as conn:  # one transaction: all or nothing
        code_col, name_col, version = find_columns(conn)

        # Suburbs point to districts: clear that link first, so stale districts can be
        # deleted. Step 3 sets it again.
        conn.execute("UPDATE area_boundaries SET parent_id = NULL WHERE level = 'suburb'")

        # --- 1. districts ---------------------------------------------------------
        conn.execute(
            f"""DELETE FROM area_boundaries
                WHERE level = 'district'
                  AND code NOT IN (SELECT "{code_col}"::text FROM {STAGING})"""
        )
        districts = conn.execute(
            f"""
            INSERT INTO area_boundaries
                (level, code, name, geom, geom_display, source, source_version)
            SELECT 'district', code, name, g,
                   -- 50 m is plenty for a whole district on screen
                   ST_Multi(ST_CollectionExtract(
                       ST_MakeValid(ST_SimplifyPreserveTopology(g, 50)), 3)),
                   'statsnz', %(version)s
            FROM (SELECT "{code_col}"::text AS code, "{name_col}" AS name,
                         ST_Multi(ST_CollectionExtract(ST_MakeValid(geom), 3)) AS g
                  FROM {STAGING}
                  WHERE "{code_col}"::text <> %(outside)s
                    AND geom IS NOT NULL AND NOT ST_IsEmpty(geom)) t
            ON CONFLICT (level, code) DO UPDATE SET
                name = EXCLUDED.name, geom = EXCLUDED.geom,
                geom_display = EXCLUDED.geom_display,
                source_version = EXCLUDED.source_version, updated_at = now()
            """,
            {"version": version, "outside": OUTSIDE_TA_CODE},
        ).rowcount
        print(f"Districts: {districts}")

        # --- 2. suburbs (from SA2 2019, for now) -----------------------------------
        conn.execute(
            """DELETE FROM area_boundaries
               WHERE level = 'suburb' AND source = 'statsnz'
                 AND code NOT IN (SELECT sa2_code FROM area_sa2 WHERE name !~ %s)""",
            (WATER,),
        )
        suburbs = conn.execute(
            """
            INSERT INTO area_boundaries
                (level, code, name, kind, geom, geom_display, source, source_version)
            SELECT 'suburb', sa2_code,
                   regexp_replace(name, ' \\(.+\\)$', ''),  -- "X (Hamilton City)" -> "X"
                   'SA2', geom, geom_display, 'statsnz', %(version)s
            FROM area_sa2
            WHERE name !~ %(water)s
            ON CONFLICT (level, code) DO UPDATE SET
                name = EXCLUDED.name, kind = EXCLUDED.kind, geom = EXCLUDED.geom,
                geom_display = EXCLUDED.geom_display,
                source_version = EXCLUDED.source_version, updated_at = now()
            """,
            {"version": SA2_VERSION, "water": WATER},
        ).rowcount
        print(f"Suburbs: {suburbs}")

        # --- 3. parent: the district holding most of each suburb -------------------
        # `&&` (boxes overlap) uses the GIST index to find candidates fast;
        # DISTINCT ON keeps the biggest overlap per suburb.
        linked = conn.execute(
            """
            UPDATE area_boundaries s
            SET parent_id = best.district_id, town_city = best.district_name
            FROM (
                SELECT DISTINCT ON (s.id) s.id AS suburb_id, d.id AS district_id,
                       d.name AS district_name
                FROM area_boundaries s
                JOIN area_boundaries d
                  ON d.level = 'district' AND d.geom && s.geom
                 AND ST_Intersects(d.geom, s.geom)
                WHERE s.level = 'suburb'
                ORDER BY s.id, ST_Area(ST_Intersection(d.geom, s.geom)) DESC
            ) best
            WHERE s.id = best.suburb_id
            """
        ).rowcount
        orphans = conn.execute(
            "SELECT count(*) FROM area_boundaries WHERE level = 'suburb' AND parent_id IS NULL"
        ).fetchone()[0]
        print(f"Suburbs linked to a district: {linked} (without a district: {orphans})")

        # --- 3b. district outline for the map: land only ---------------------------
        # The legal boundary goes 12 nautical miles out to sea. For the map (and for
        # the box the search zooms to) use the union of its land suburbs.
        conn.execute(
            """
            UPDATE area_boundaries d
            SET geom_display = land.g
            FROM (
                SELECT parent_id,
                       ST_Multi(ST_CollectionExtract(ST_MakeValid(
                           ST_SimplifyPreserveTopology(ST_Union(geom), 50)), 3)) AS g
                FROM area_boundaries
                WHERE level = 'suburb' AND parent_id IS NOT NULL
                GROUP BY parent_id
            ) land
            WHERE d.id = land.parent_id
            """
        )

        # --- 4. rent link ----------------------------------------------------------
        conn.execute(
            """DELETE FROM area_suburb_sa2
               WHERE area_id IN (SELECT id FROM area_boundaries WHERE level = 'suburb')"""
        )
        rent_links = conn.execute(
            """
            INSERT INTO area_suburb_sa2 (area_id, sa2_id, overlap_share)
            SELECT a.id, s.id, 1.0  -- a suburb IS its SA2 for now
            FROM area_boundaries a JOIN area_sa2 s ON s.sa2_code = a.code
            WHERE a.level = 'suburb' AND a.source = 'statsnz'
            """
        ).rowcount
        print(f"Rent links: {rent_links}")

        # --- checks: stop (and undo everything) if the result looks wrong ----------
        if districts not in EXPECTED_DISTRICTS:
            raise SystemExit(
                f"Expected about 67 districts, got {districts}: is this the right file? "
                "Nothing was changed."
            )

        conn.execute(f"DROP TABLE {STAGING}")
        update_data_source(conn, "stats_ta", version, districts)
    print("Done.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
