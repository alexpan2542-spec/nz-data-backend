"""Build trail_huts (DOC huts).

Usage:
    .venv/bin/python -m etl.trails.import_huts data/raw/kiwitrail/DOC_Huts.geojson

The file is DOC "Huts" (GeoJSON, WGS84 points). x and y are DOC's own NZTM
coordinates, kept as source_x/source_y; the map uses geom.
Run build_weather_links afterwards to fill niwa_weather_url.
"""

import sys

from etl.common import connect, update_data_source
from etl.trails.common import DOC_DATE, STAGING, check_count, empty_table, stage_geojson


def main(path: str) -> None:
    with connect() as conn:
        stage_geojson(conn, path)
        empty_table(conn, "trail_huts")
        count = conn.execute(
            f"""
            INSERT INTO trail_huts
                (source_objectid, asset_id, global_id, name, place, region,
                 location_string, bookable, facilities, has_alerts, thumbnail_url,
                 source_page_url, source_x, source_y, source_loaded_at, geom)
            SELECT (p->>'OBJECTID')::bigint, (p->>'assetId')::bigint,
                   (p->>'GlobalID')::uuid, p->>'name', p->>'place', p->>'region',
                   p->>'locationString', p->>'bookable', p->>'facilities',
                   p->>'hasAlerts', p->>'introductionThumbnail', p->>'staticLink',
                   (p->>'x')::numeric, (p->>'y')::numeric,
                   {DOC_DATE.format("p->>'dateLoadedToGIS'")}, geom
            FROM {STAGING}
            WHERE GeometryType(geom) IN ('POINT', 'MULTIPOINT')
            ORDER BY fid
            """
        ).rowcount
        check_count("trail_huts", count, range(500, 2000))
        update_data_source(conn, "doc_huts", None, count)
    print("Done.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
