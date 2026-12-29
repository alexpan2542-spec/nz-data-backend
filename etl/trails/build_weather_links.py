"""Fill niwa_weather_url on tracks, huts and campsites: the nearest weather station.

Usage (after the tracks, huts, campsites and weather stations are imported):
    .venv/bin/python -m etl.trails.build_weather_links

"Nearest" uses `<->`, PostGIS's distance operator, on the WGS84 points, i.e. the
distance in degrees. That is the rule the old app used (it gives the same links).
A degree of longitude is shorter than a degree of latitude in NZ (about 78 km vs
111 km), so a distance in metres would pick a different station for about 1 place
in 10. For a weather forecast nearby, both are fine.
For a track, the distance is from its line (the closest point of the line).
"""

import sys

from etl.common import connect

TABLES = ["trail_tracks", "trail_huts", "trail_campsites"]


def main() -> None:
    with connect() as conn:
        for table in TABLES:
            # For each row, the station with the smallest distance (the GiST index
            # on the stations makes ORDER BY ... LIMIT 1 fast).
            updated = conn.execute(
                f"""
                UPDATE {table} x
                SET niwa_weather_url = (
                    SELECT w.url FROM trail_weather_station w
                    WHERE w.geom IS NOT NULL
                    ORDER BY w.geom <-> x.geom
                    LIMIT 1
                )
                """
            ).rowcount
            missing = conn.execute(
                f"SELECT count(*) FROM {table} WHERE niwa_weather_url IS NULL"
            ).fetchone()[0]
            print(f"{table}: {updated} rows, {missing} without a station")
    print("Done.")


if __name__ == "__main__":
    if len(sys.argv) != 1:
        sys.exit(__doc__)
    main()
