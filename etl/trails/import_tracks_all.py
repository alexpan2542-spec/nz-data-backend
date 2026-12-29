"""Build trail_tracks_all: every track DOC manages (its asset list).

Usage:
    .venv/bin/python -m etl.trails.import_tracks_all data/raw/kiwitrail/DOC_Tracks_EAM.geojson

The file is DOC "Tracks" from its asset system (EAM), GeoJSON in WGS84 with heights
(3D lines). It has about 3,200 tracks, more than the ~1,350 "Walking Experiences"
(trail_tracks), but no descriptions. The API doesn't use it yet.

doc_url, match_score and match_method stay empty: the old app planned to match these
tracks to DOC web pages, but that never produced data.
"""

import sys

from etl.common import connect, update_data_source
from etl.trails.common import STAGING, check_count, empty_table, stage_geojson


def main(path: str) -> None:
    with connect() as conn:
        stage_geojson(conn, path)
        empty_table(conn, "trail_tracks_all")
        count = conn.execute(
            f"""
            INSERT INTO trail_tracks_all
                (objectid, tech_object_name, floc_id, equipment_id, object_type,
                 sub_object_type, gis_status, geom)
            SELECT (p->>'OBJECTID')::bigint, p->>'TechObjectName', p->>'FlocID',
                   p->>'EquipmentID', p->>'ObjectType', p->>'SubObjectType',
                   p->>'GISStatus', geom
            FROM {STAGING}
            ORDER BY fid
            """
        ).rowcount
        check_count("trail_tracks_all", count, range(2000, 6000))
        update_data_source(conn, "doc_tracks_eam", None, count)
    print("Done.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
