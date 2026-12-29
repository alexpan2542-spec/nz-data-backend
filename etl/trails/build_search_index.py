"""Fill trail_search_index: every name the KiwiTrail search box can find.

Usage (after all the other trail tables, and the area tables, are imported):
    .venv/bin/python -m etl.trails.build_search_index

One row per thing, from:
    regions (trail_regional_boundaries), districts and suburbs (area_boundaries),
    tracks, huts, campsites (DOC), and LINZ place names (trail_nz_gazetteer).

`weight` says how important a thing is, so that typing "hamilton" shows the city
before "Hamilton Creek". `context` is shown under the name ("Hut · Canterbury").
Gazetteer names have no region (only 838 of 54,647 do), so every row gets its region
from the regional council outline it lies in. Names that lie in no region (under the
sea, Antarctica) are left out, and so are the old ones (replaced, discontinued).
About 15 seconds.
"""

import sys

from etl.common import connect
from etl.trails.common import check_count, empty_table

TABLE = "trail_search_index"

# LINZ feature types left out: under the sea, official-only names, and types that
# a better source already gives (suburbs from Stats NZ, tracks from DOC).
EXCLUDED_TYPES = [
    "Abyssal Plain", "Appellation", "Bank", "Building", "Channel", "Deep", "Facility",
    "Fracture Zone", "Guyot", "Historic Antarctic", "Local Authority", "Marine Feature",
    "Railway Crossing", "Railway Junction", "Railway Line", "Rise", "Road", "Sea",
    "Sea Valley", "Seachannel", "Seamount", "Seamount Chain", "Shelf", "Shelf-Edge",
    "Shoal", "Sill", "Suburb", "Track", "Trench", "Trough",
]  # fmt: skip
OLD_NAMES = ["Unofficial Replaced", "Unofficial Discontinued"]

# Weight of a LINZ place name by its type; any other type gets 20 (streams, bays,
# points, ridges...). For comparison: region 100, district 90, suburb 80,
# track 70, hut and campsite 60.
GAZETTEER_WEIGHTS = {
    90: ["City", "Town"],
    80: ["National Park", "Conservation Park", "Forest Park", "Village"],
    60: ["Locality", "Lake", "Glacier"],
    40: [
        "Hill", "Peak", "Volcano", "Range", "Pass", "Saddle", "Waterfall", "Island",
        "Beach", "Valley", "Canyon", "Cave", "Crater", "Plateau", "Peninsula", "Cape",
        "Forest", "Bush", "Wetland", "Spring", "Pool", "Trig Station", "Historic Site",
        "Scenic Reserve", "Recreation Reserve", "Historic Reserve", "Nature Reserve",
        "Scientific Reserve", "Marine Reserve", "Ecological Area", "Wilderness Area",
        "Sanctuary Area", "Amenity Area", "Port",
    ],
}  # fmt: skip


def sql_list(values: list[str]) -> str:
    """['a', "b's"] -> 'a', 'b''s'  (for IN (...); the values are our own constants)."""
    return ", ".join("'" + v.replace("'", "''") + "'" for v in values)


def gazetteer_weight_sql() -> str:
    cases = " ".join(
        f"WHEN g.feat_type IN ({sql_list(types)}) THEN {weight}"
        for weight, types in GAZETTEER_WEIGHTS.items()
    )
    return f"CASE {cases} ELSE 20 END"


# The region a point lies in, by name ("Waikato", not "Waikato Region").
REGION_OF = "(SELECT r.name FROM _regions r WHERE ST_Intersects(r.geom, {point}) LIMIT 1)"
# [w, s, e, n] of a geometry, for "fit the map to it"
BBOX_OF = "ARRAY[ST_XMin({g}), ST_YMin({g}), ST_XMax({g}), ST_YMax({g})]"

COLUMNS = "(kind, type, label, ref_id, name, context, weight, point, bbox)"

INSERTS = {
    "regions": f"""
        INSERT INTO {TABLE} {COLUMNS}
        SELECT 'place', 'region', 'Region', id, region_name, NULL, 100,
               ST_PointOnSurface(geom), {BBOX_OF.format(g="geom")}
        FROM trail_regional_boundaries
        WHERE region_name <> 'Area Outside Region'
    """,
    "districts": f"""
        INSERT INTO {TABLE} {COLUMNS}
        SELECT 'place', 'district', 'District', a.id, a.name,
               {REGION_OF.format(point="p.point")}, 90, p.point, {BBOX_OF.format(g="p.g")}
        FROM area_boundaries a
        CROSS JOIN LATERAL (SELECT ST_Transform(a.geom, 4326) AS g) t
        CROSS JOIN LATERAL (SELECT t.g, ST_PointOnSurface(t.g) AS point) p
        WHERE a.level = 'district'
    """,
    # A suburb's context is its town or city ("Hamilton City"): more useful than the region
    "suburbs": f"""
        INSERT INTO {TABLE} {COLUMNS}
        SELECT 'place', 'suburb', 'Suburb', a.id, a.name, a.town_city, 80,
               ST_PointOnSurface(g), {BBOX_OF.format(g="g")}
        FROM area_boundaries a
        CROSS JOIN LATERAL (SELECT ST_Transform(a.geom, 4326) AS g) t
        WHERE a.level = 'suburb'
    """,
    # Same marker point as /api/trails/tracks/{id} (a point on the line)
    "tracks": f"""
        INSERT INTO {TABLE} {COLUMNS}
        SELECT 'item', 'track', 'Track', t.id, t.name,
               {REGION_OF.format(point="p.point")}, 70, p.point, {BBOX_OF.format(g="t.geom")}
        FROM trail_tracks t
        CROSS JOIN LATERAL (SELECT ST_PointOnSurface(t.geom) AS point) p
        WHERE t.name IS NOT NULL
    """,
    "huts": f"""
        INSERT INTO {TABLE} {COLUMNS}
        SELECT 'item', 'hut', 'Hut', h.id, h.name,
               {REGION_OF.format(point="h.geom")}, 60, h.geom, NULL
        FROM trail_huts h
        WHERE h.name IS NOT NULL
    """,
    "campsites": f"""
        INSERT INTO {TABLE} {COLUMNS}
        SELECT 'item', 'campsite', 'Campsite', c.id, c.name,
               {REGION_OF.format(point="c.geom")}, 60, c.geom, NULL
        FROM trail_campsites c
    """,
    # type: "National Park" -> national_park. Only names inside a region (INNER JOIN).
    "place names": f"""
        INSERT INTO {TABLE} {COLUMNS}
        SELECT 'place', lower(regexp_replace(g.feat_type, '[^A-Za-z]+', '_', 'g')),
               g.feat_type, g.id, g.name, r.name, {gazetteer_weight_sql()}, g.geom, NULL
        FROM trail_nz_gazetteer g
        CROSS JOIN LATERAL (
            SELECT r.name FROM _regions r WHERE ST_Intersects(r.geom, g.geom) LIMIT 1
        ) r
        WHERE g.name IS NOT NULL AND g.geom IS NOT NULL
          AND g.feat_type NOT IN ({sql_list(EXCLUDED_TYPES)})
          AND g.status NOT IN ({sql_list(OLD_NAMES)})
    """,
}


def main() -> None:
    with connect() as conn:
        # Region outlines with short names, and an index for the point-in-polygon tests.
        # "Area Outside Region" is the Chatham Islands and the sub-Antarctic islands.
        conn.execute("""
            CREATE TEMP TABLE _regions ON COMMIT DROP AS
            SELECT CASE region_name WHEN 'Area Outside Region' THEN 'Outer islands'
                        ELSE regexp_replace(region_name, ' Region$', '') END AS name,
                   ST_Subdivide(geom, 256) AS geom   -- small pieces: much faster tests
            FROM trail_regional_boundaries
        """)
        conn.execute("CREATE INDEX ON _regions USING gist (geom)")
        conn.execute("ANALYZE _regions")

        empty_table(conn, TABLE)
        for label, sql in INSERTS.items():
            rows = conn.execute(sql).rowcount
            print(f"{label}: {rows}")

        total = conn.execute(f"SELECT count(*) FROM {TABLE}").fetchone()[0]
        check_count(TABLE, total, range(45_000, 65_000))
        # Fresh statistics, so the planner uses the trigram index from the first search
        conn.execute(f"ANALYZE {TABLE}")


if __name__ == "__main__":
    if len(sys.argv) != 1:
        sys.exit(__doc__)
    main()
