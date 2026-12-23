"""Import Stats NZ SA2 2019 boundaries into area_sa2.

Usage:
    .venv/bin/python -m etl.areas.import_sa2 \\
        data/raw/statsnz-statistical-area-2-2019-generalised-SHP.zip

These boundaries match the MBIE rent data (which uses SA2 2018/2019 codes).
Run this before import_boundaries and the rent import.
"""

import os
import sys

from etl.common import connect, gdal_path, ogr_load, update_data_source

STAGING = "_stg_sa2"
VERSION = "SA2 2019 generalised"


def main(zip_path: str) -> None:
    shp = gdal_path(zip_path)
    # Shapefile column names are cut to 10 characters: rename them here.
    layer = os.path.basename(shp)[:-4]
    ogr_load(
        shp,
        STAGING,
        "-sql",
        f'SELECT "SA22019_V1" AS sa2_code, "SA22019__1" AS name FROM "{layer}"',
    )

    with connect() as conn:  # one transaction
        count = conn.execute(
            f"SELECT count(*) FROM {STAGING} WHERE geom IS NOT NULL AND NOT ST_IsEmpty(geom)"
        ).fetchone()[0]
        print(f"Read {count} areas with a shape.")
        upserted = conn.execute(
            f"""
            INSERT INTO area_sa2 (sa2_code, name, geom, geom_display, source_version)
            SELECT sa2_code, name, g,
                   ST_Multi(ST_CollectionExtract(
                       ST_MakeValid(ST_SimplifyPreserveTopology(g, 10)), 3)),
                   %s
            FROM (SELECT sa2_code, name,
                         ST_Multi(ST_CollectionExtract(ST_MakeValid(geom), 3)) AS g
                  FROM {STAGING}
                  WHERE geom IS NOT NULL AND NOT ST_IsEmpty(geom)) t
            ON CONFLICT (sa2_code) DO UPDATE SET
                name = EXCLUDED.name, geom = EXCLUDED.geom,
                geom_display = EXCLUDED.geom_display,
                source_version = EXCLUDED.source_version, updated_at = now()
            """,
            (VERSION,),
        ).rowcount
        conn.execute(f"DROP TABLE {STAGING}")
        update_data_source(conn, "stats_sa2_2019", VERSION, upserted)
    print(f"Done: {upserted} areas inserted or updated.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
