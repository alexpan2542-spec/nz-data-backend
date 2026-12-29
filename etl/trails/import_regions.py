"""Build trail_regional_boundaries (the 16 regions + "Area Outside Region").

Usage:
    .venv/bin/python -m etl.trails.import_regions \\
        data/raw/kiwitrail/statsnz-regional-council-2025-SHP.zip

The file is Stats NZ "Regional Council 2025" (generalised), as a Shapefile or a .zip
holding one, in WGS84. A Shapefile cuts column names to 10 characters:
REGC2025_V = code, REGC2025_1 = name.

geom_simple is a lighter outline for the map: simplified by 0.01 degrees (about 1 km).
"""

import sys

from etl.common import connect, gdal_path, ogr2ogr, update_data_source
from etl.trails.common import check_count, empty_table

STAGING = "_stg_regions"


def main(path: str) -> None:
    # -nlt GEOMETRY: keep each shape as it is (Polygon or MultiPolygon).
    ogr2ogr(gdal_path(path), STAGING, "-t_srs", "EPSG:4326", "-nlt", "GEOMETRY",
            "-lco", "FID=ogc_fid")  # fmt: skip

    with connect() as conn:
        empty_table(conn, "trail_regional_boundaries")
        count = conn.execute(
            f"""
            INSERT INTO trail_regional_boundaries
                (region_code, region_name, land_area, area_sq_km, shape_length,
                 geom, geom_simple)
            SELECT regc2025_v, regc2025_1, land_area_, area_sq_km, shape_leng,
                   geom, ST_Multi(ST_SimplifyPreserveTopology(geom, 0.01))
            FROM {STAGING}
            ORDER BY ogc_fid
            """
        ).rowcount
        check_count("trail_regional_boundaries", count, range(17, 18))
        conn.execute(f"DROP TABLE {STAGING}")
        update_data_source(conn, "stats_regional_council", "REGC 2025", count)
    print("Done.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
