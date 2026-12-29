"""Build trail_weather_station (NIWA forecast widgets for parks and national parks).

Usage (run import_gazetteer first):
    .venv/bin/python -m etl.trails.import_weather_stations

Reads etl/trails/niwa_weather_stations.csv, a small list kept in this repo. It was
made once in the old KiwiTrail project:
  1. a browser script collected NIWA's widget list (category, name, widget URL);
  2. each name was matched to an official LINZ place name (exact match first, then
     fuzzy matching; one low-confidence match was checked by hand).
The CSV stores the result, with the place's LINZ name_id. Those were one-off
research steps, so they aren't part of the rebuild.

Each station's position is its gazetteer place's point.
"""

import csv
import sys
from pathlib import Path

from etl.common import connect, update_data_source
from etl.trails.common import check_count, empty_table

CSV_PATH = Path(__file__).with_name("niwa_weather_stations.csv")
STAGING = "_stg_weather"


def main() -> None:
    with CSV_PATH.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    with connect() as conn:
        conn.execute(
            f"""CREATE TEMP TABLE {STAGING} (
                    n serial, category_id integer, name text, url text, type text,
                    gazetteer_name_id bigint, gazetteer_name text, match_method text,
                    match_score double precision) ON COMMIT DROP"""
        )
        columns = list(rows[0])
        with conn.cursor().copy(f"COPY {STAGING} ({', '.join(columns)}) FROM STDIN") as copy:
            for row in rows:
                copy.write_row([row[c] or None for c in columns])

        unknown = conn.execute(
            f"""SELECT s.gazetteer_name_id FROM {STAGING} s
                LEFT JOIN trail_nz_gazetteer g ON g.name_id = s.gazetteer_name_id
                WHERE g.id IS NULL"""
        ).fetchall()
        if unknown:
            raise SystemExit(
                f"{len(unknown)} gazetteer name_ids not found (e.g. {unknown[0][0]}): "
                "run import_gazetteer first. Nothing was changed."
            )

        empty_table(conn, "trail_weather_station")
        count = conn.execute(
            f"""
            INSERT INTO trail_weather_station
                (category_id, name, url, type, gazetteer_id, gazetteer_name,
                 gazetteer_match_method, gazetteer_match_score, lat, lon, geom)
            SELECT s.category_id, s.name, s.url, s.type, g.id, s.gazetteer_name,
                   s.match_method, s.match_score, g.crd_latitude, g.crd_longitude, g.geom
            FROM {STAGING} s JOIN trail_nz_gazetteer g ON g.name_id = s.gazetteer_name_id
            ORDER BY s.n
            """
        ).rowcount
        check_count("trail_weather_station", count, range(len(rows), len(rows) + 1))
        update_data_source(conn, "niwa_weather", None, count)
    print("Done. Next: build_weather_links.")


if __name__ == "__main__":
    if len(sys.argv) != 1:
        sys.exit(__doc__)
    main()
