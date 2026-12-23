"""Import MoE school enrolment zones into school_zones.

Usage:
    .venv/bin/python -m etl.schools.import_zones data/raw/Enrolmentschememaster.zip

Run import_schools.py first: every zone must belong to a school.

How it works (safe to run again with next term's file):
1. ogr2ogr reads the MapInfo .TAB straight from the zip into a staging table.
   The file is NZTM but has no EPSG code, so we set EPSG:2193 ourselves.
2. In ONE transaction:
   - fix invalid shapes and make every shape a MultiPolygon,
   - upsert on moe_poly_id (MoE PolyID),
   - delete zones that are no longer in the file (abandoned schemes).
"""

import re
import sys

from etl.common import connect, gdal_path, ogr2ogr, update_data_source

STAGING = "_stg_school_zones"
MIN_RATIO = 0.8  # stop if the file has < 80% of the current zones


def main(zip_path: str) -> None:
    tab_path = gdal_path(zip_path, (".tab",))
    match = re.search(r"v\d{8}", tab_path)  # source version like 'v26112026'
    version = match.group(0) if match else tab_path.rsplit("/", 1)[-1]
    ogr2ogr(
        tab_path,
        STAGING,
        "-a_srs", "EPSG:2193",  # the file is NZTM, but unnamed
        "-nlt", "GEOMETRY",  # accept mixed polygon types; fixed in SQL
    )  # fmt: skip
    print(f"Zones file version {version}.")

    with connect() as conn:  # one transaction; commits at the end
        in_file = conn.execute(f"SELECT count(*) FROM {STAGING}").fetchone()[0]
        current = conn.execute("SELECT count(*) FROM school_zones").fetchone()[0]
        print(f"Read {in_file} zones from the file; {current} in the database now.")
        if current and in_file < current * MIN_RATIO:
            sys.exit(
                f"STOP: file has {in_file} zones, database has {current}. Is the download broken?"
            )

        orphans = conn.execute(f"""
            SELECT z.schoolid, z.polyname FROM {STAGING} z
            WHERE NOT EXISTS (SELECT 1 FROM school_directory s
                              WHERE s.moe_number = z.schoolid AND s.status <> 'closed')
        """).fetchall()
        for school_id, name in orphans:
            print(f"  WARNING: zone {name!r}: school {school_id} not found, skipped")

        upserted = conn.execute(
            f"""
            INSERT INTO school_zones AS t (
                moe_poly_id, school_id, name, approved_on, effective_from, geom, source_version)
            SELECT z.polyid, s.id, z.polyname, z.approvaldate, z.effectivedate,
                   ST_Multi(ST_CollectionExtract(ST_MakeValid(z.geom), 3)),
                   %s
            FROM {STAGING} z
            JOIN school_directory s ON s.moe_number = z.schoolid AND s.status <> 'closed'
            ON CONFLICT (moe_poly_id) DO UPDATE SET
                school_id = EXCLUDED.school_id, name = EXCLUDED.name,
                approved_on = EXCLUDED.approved_on, effective_from = EXCLUDED.effective_from,
                geom = EXCLUDED.geom, source_version = EXCLUDED.source_version,
                updated_at = now()
        """,
            (version,),
        ).rowcount

        deleted = conn.execute(f"""
            DELETE FROM school_zones
            WHERE moe_poly_id NOT IN (SELECT polyid FROM {STAGING})
        """).rowcount

        conn.execute(f"DROP TABLE {STAGING}")
        update_data_source(conn, "moe_zones", version, upserted)

    print(f"Done: {upserted} inserted or updated, {deleted} removed (abandoned schemes).")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
