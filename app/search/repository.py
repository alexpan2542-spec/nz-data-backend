"""SQL for /api/search-index. 5 decimal places is about 1 m: enough to fly the map
there, and it keeps the download small (it has thousands of rows)."""

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

# Point and box come from geom_display: simplified and land only (council boundaries
# go 12 nautical miles out to sea; the outline for the map doesn't).
AREA_SHAPE_COLUMNS = """
    round(ST_Y(p)::numeric, 5)::float8 AS lat,
    round(ST_X(p)::numeric, 5)::float8 AS lng,
    round(ST_XMin(b)::numeric, 5)::float8 AS min_lng,
    round(ST_YMin(b)::numeric, 5)::float8 AS min_lat,
    round(ST_XMax(b)::numeric, 5)::float8 AS max_lng,
    round(ST_YMax(b)::numeric, 5)::float8 AS max_lat
"""
AREA_SHAPES = """
    CROSS JOIN LATERAL (
        SELECT ST_Transform(ST_PointOnSurface(a.geom_display), 4326) AS p,
               box2d(ST_Transform(a.geom_display, 4326)) AS b
    ) shapes
"""


def open_schools(db: Session) -> list[RowMapping]:
    """Open schools only (the map shows open schools only, too)."""
    sql = """
        SELECT s.id, s.name,
               nullif(trim(s.suburb), '') AS suburb,
               nullif(trim(s.city), '') AS city,
               s.school_type, y.year_from, y.year_to, s.authority, s.has_enrolment_scheme,
               EXISTS (SELECT 1 FROM school_zones z WHERE z.school_id = s.id) AS has_zone_polygon,
               round(ST_Y(ST_Transform(s.geom, 4326))::numeric, 5)::float8 AS lat,
               round(ST_X(ST_Transform(s.geom, 4326))::numeric, 5)::float8 AS lng
        FROM school_directory s
        LEFT JOIN school_years_taught y USING (moe_number)
        WHERE s.status = 'open'
        ORDER BY s.name, s.id
    """
    return db.execute(text(sql)).mappings().all()


def suburbs(db: Session) -> list[RowMapping]:
    """Suburbs, with the council that holds most of each (to tell same names apart).
    Their id is the same id /api/areas uses, so the map can highlight the choice."""
    sql = f"""
        SELECT a.id, a.name, a.town_city, {AREA_SHAPE_COLUMNS}
        FROM area_boundaries a
        {AREA_SHAPES}
        WHERE a.level = 'suburb'
        ORDER BY a.name, a.town_city, a.id
    """
    return db.execute(text(sql)).mappings().all()


def districts(db: Session) -> list[RowMapping]:
    """Cities and districts, with the number of open schools inside each (the full legal
    boundary, so coastal schools count). `&&` lets the GIST index find candidates fast
    before the exact ST_Contains test."""
    sql = f"""
        SELECT a.id, a.name,
               (SELECT count(*) FROM school_directory s
                WHERE s.status = 'open' AND s.geom && a.geom
                  AND ST_Contains(a.geom, s.geom)) AS schools,
               {AREA_SHAPE_COLUMNS}
        FROM area_boundaries a
        {AREA_SHAPES}
        WHERE a.level = 'district'
        ORDER BY a.name, a.id
    """
    return db.execute(text(sql)).mappings().all()
