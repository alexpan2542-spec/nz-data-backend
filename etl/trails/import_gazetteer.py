"""Build trail_nz_gazetteer (LINZ official place names).

Usage:
    .venv/bin/python -m etl.trails.import_gazetteer data/raw/kiwitrail/gaz_csv.csv

The file is the New Zealand Gazetteer CSV download from gazetteer.linz.govt.nz
(about 55,000 names: peaks, streams, huts, localities...). The CSV's columns are the
table's columns; geom is a point from crd_longitude/crd_latitude.
The weather stations take their position from here (import_weather_stations).
"""

import sys
from pathlib import Path

from etl.common import connect, update_data_source
from etl.trails.common import check_count, empty_table

STAGING = "_stg_gazetteer"


def main(path: str) -> None:
    with connect() as conn:
        with Path(path).open(encoding="utf-8-sig") as f:  # the file starts with a BOM
            header = f.readline().strip().split(",")
            conn.execute(
                f"CREATE TEMP TABLE {STAGING} ({', '.join(f'{c} text' for c in header)}) "
                "ON COMMIT DROP"
            )
            f.seek(0)
            with conn.cursor().copy(f"COPY {STAGING} FROM STDIN (FORMAT csv, HEADER)") as copy:
                while chunk := f.read(1 << 20):
                    copy.write(chunk)

        # Every column of the table except id and geom, cast from the CSV's text.
        columns = conn.execute(
            """
            SELECT column_name, data_type FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = 'trail_nz_gazetteer'
              AND column_name NOT IN ('id', 'geom')
            ORDER BY ordinal_position
            """
        ).fetchall()
        missing = [c for c, _ in columns if c not in header]
        if missing:
            raise SystemExit(f"Columns missing in the CSV: {missing}. Nothing was changed.")

        def cast(column: str, data_type: str) -> str:
            if column == "accuracy_rating":  # "6.0" in some rows: round to a whole number
                return f"round(NULLIF({column}, '')::numeric)::integer"
            if data_type == "text":
                return f"NULLIF({column}, '')"
            return f"NULLIF({column}, '')::{data_type}"

        empty_table(conn, "trail_nz_gazetteer")
        count = conn.execute(
            f"""
            INSERT INTO trail_nz_gazetteer ({", ".join(c for c, _ in columns)}, geom)
            SELECT {", ".join(cast(c, t) for c, t in columns)},
                   ST_SetSRID(ST_MakePoint(NULLIF(crd_longitude, '')::float8,
                                           NULLIF(crd_latitude, '')::float8), 4326)
            FROM {STAGING}
            """
        ).rowcount
        check_count("trail_nz_gazetteer", count, range(40_000, 80_000))
        update_data_source(conn, "linz_gazetteer", None, count)
    print("Done.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
