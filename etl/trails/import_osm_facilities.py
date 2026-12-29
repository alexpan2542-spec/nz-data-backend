"""Build trail_osm_facilities (toilets, parking, water, shelters, viewpoints, picnic
sites and peaks from OpenStreetMap).

Usage:
    .venv/bin/python -m etl.trails.import_osm_facilities data/raw/kiwitrail/osm_resources.geojson

The file is an OpenStreetMap export of NZ points (GeoJSON, made with Overpass Turbo):
each feature's properties are its OSM tags (amenity=toilets, ele=1170, ...).

- facility_type: from the tags, see FACILITY_TYPES. Other points are left out.
- elevation: the `ele` tag in metres, when it is a number.
- attr: the useful tags (ATTR_TAGS) as JSON, for the details panel.
"""

import sys

from etl.common import connect, update_data_source
from etl.trails.common import STAGING, check_count, empty_table, stage_geojson

# (tag, value) -> facility_type. The first match wins.
FACILITY_TYPES = [
    ("amenity", "toilets", "toilet"),
    ("amenity", "parking", "parking"),
    ("amenity", "drinking_water", "drinking_water"),
    ("amenity", "shelter", "shelter"),
    ("tourism", "viewpoint", "viewpoint"),
    ("tourism", "picnic_site", "picnic_site"),
    ("natural", "peak", "peak"),
]

# Tags kept in attr (check dates and other noise are left out).
ATTR_TAGS = [
    "amenity", "tourism", "natural", "access", "wheelchair", "fee", "opening_hours",
    "operator", "description", "capacity", "surface", "website", "url", "phone",
    "shelter", "shelter_type", "drinking_water", "toilets", "toilet", "parking",
    "viewpoint", "picnic_table", "bbq", "bench", "dog", "lit", "covered", "indoor",
    "supervised", "reservation", "caravans", "tents", "sanitary_dump_station",
    "power_supply", "shower", "hot_water", "cold_water", "male", "female", "unisex",
    "gender_segregated", "toilets:wheelchair", "toilets:access", "toilets:disabled",
    "toilets:fee", "toilets:number", "toilets:paper_supplied", "toilets:handwashing",
    "toilets:handwashing:soap", "toilets:hot_water",
]  # fmt: skip

NUMBER = r"^\s*[-+]?(\d+\.?\d*|\.\d+)\s*$"


def main(path: str) -> None:
    facility_type = (
        "CASE "
        + " ".join(
            f"WHEN p->>'{tag}' = '{value}' THEN '{ftype}'" for tag, value, ftype in FACILITY_TYPES
        )
        + " END"
    )
    tags = ", ".join(f"'{t}'" for t in ATTR_TAGS)

    with connect() as conn:
        stage_geojson(conn, path)
        empty_table(conn, "trail_osm_facilities")
        count = conn.execute(
            f"""
            INSERT INTO trail_osm_facilities
                (osm_id, osm_type, name, facility_type, elevation, attr, geom)
            SELECT COALESCE(p->>'@id', p->>'id'), 'node', p->>'name', ftype,
                   CASE WHEN p->>'ele' ~ %(number)s
                        THEN round((p->>'ele')::numeric)::integer END,
                   -- only the wanted tags with a value; {{}} when there are none
                   (SELECT COALESCE(jsonb_object_agg(key, value), '{{}}')
                    FROM jsonb_each(p) WHERE key IN ({tags}) AND value <> 'null'),
                   geom
            FROM (SELECT *, {facility_type} AS ftype FROM {STAGING}) s
            WHERE ftype IS NOT NULL AND GeometryType(geom) = 'POINT'
            ORDER BY fid
            """,
            {"number": NUMBER},
        ).rowcount
        check_count("trail_osm_facilities", count, range(10_000, 50_000))
        update_data_source(conn, "osm_facilities", None, count)
    print("Done.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
