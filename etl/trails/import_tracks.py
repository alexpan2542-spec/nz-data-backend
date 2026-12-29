"""Build trail_tracks (DOC walking tracks) and trail_track_route (one row per line).

Usage:
    .venv/bin/python -m etl.trails.import_tracks data/raw/kiwitrail/DOC_Walking_Experiences.geojson

The file is DOC "Walking Experiences" (GeoJSON, WGS84) from DOC's open data portal:
one feature per walk, with a name, difficulty, time and a link to the DOC web page.

What it does (one transaction: all or nothing):
  1. trail_tracks: one row per walk with a line geometry (LineString or
     MultiLineString). Ids follow the order of the file.
  2. trail_track_route: each walk split into its separate lines (a MultiLineString
     becomes route 1, 2, 3...). The elevation columns stay empty: build_elevation
     fills them.

Emptying trail_tracks also empties trail_track_route and trail_track_3d, so run
build_elevation and build_weather_links again afterwards (see etl/README.md).
"""

import sys

from etl.common import connect, update_data_source
from etl.trails.common import DOC_DATE, STAGING, check_count, empty_table, stage_geojson


def main(path: str) -> None:
    with connect() as conn:
        stage_geojson(conn, path)
        empty_table(conn, "trail_tracks")

        tracks = conn.execute(
            f"""
            INSERT INTO trail_tracks
                (source_objectid, name, introduction, difficulty, completion_time,
                 has_alerts, thumbnail_url, source_page_url, source_loaded_at, geom)
            SELECT (p->>'OBJECTID')::bigint, p->>'name', p->>'introduction',
                   p->>'difficulty', p->>'completionTime', p->>'hasAlerts',
                   p->>'introductionThumbnail', p->>'walkingAndTrampingWebPage',
                   {DOC_DATE.format("p->>'dateLoadedToGIS'")}, geom
            FROM {STAGING}
            WHERE GeometryType(geom) IN ('LINESTRING', 'MULTILINESTRING')
            ORDER BY fid
            """
        ).rowcount
        check_count("trail_tracks", tracks, range(1000, 3000))

        # ST_Dump splits a MultiLineString into its lines; path[1] is the line's
        # number (NULL for a plain LineString, so 1).
        routes = conn.execute(
            """
            INSERT INTO trail_track_route (track_id, route_no, name, geom)
            SELECT t.id, COALESCE((d.path)[1], 1), t.name, d.geom
            FROM trail_tracks t CROSS JOIN LATERAL ST_Dump(t.geom) d
            WHERE GeometryType(d.geom) = 'LINESTRING'
            ORDER BY t.id, 2
            """
        ).rowcount
        print(f"trail_track_route: {routes} lines")

        update_data_source(conn, "doc_walking_experiences", None, tracks)
    print("Done. Next: build_elevation and build_weather_links (see etl/README.md).")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
