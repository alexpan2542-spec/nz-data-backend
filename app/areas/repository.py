"""SQL for /api/areas.

Rent is published per SA2 area, so each suburb takes the rent of the SA2 it overlaps
most (area_suburb_sa2). Today suburbs ARE SA2 areas (share 1.0), so that is exact;
when suburbs come from LINZ later, the same rule still works.
"""

from datetime import date

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.core.geo import BBOX_2193_SQL, BBox, bbox_params

# Most suburbs have only a few new tenancies a quarter, so MBIE often leaves the
# median out (too few bonds). Using the newest figure from the last 12 months, not only
# the latest quarter, gives a figure for about 1,150 of 2,159 suburbs (3 bedrooms)
# instead of about 680. Each figure says its quarter.
RECENT_MONTHS = 12

# The SA2 each suburb takes its rent from: the one it overlaps most.
# LATERAL = "for each area row, run this subquery" (like a loop in SQL).
RENT_SA2_JOIN = """
    LEFT JOIN LATERAL (
        SELECT l.sa2_id, s.sa2_code
        FROM area_suburb_sa2 l JOIN area_sa2 s ON s.id = l.sa2_id
        WHERE l.area_id = a.id
        ORDER BY l.overlap_share DESC, l.sa2_id
        LIMIT 1
    ) sa2 ON true
"""


def latest_quarter(db: Session) -> date | None:
    return db.execute(text("SELECT max(quarter) FROM rent_bonds")).scalar()


def suburbs_in_bbox(
    db: Session, bbox: BBox, bedrooms: str, quarter: date | None, limit: int
) -> list[RowMapping]:
    """Suburb outlines in the box, a point inside each, and the headline rent:
    the newest quarter (in the last 12 months) that has a median."""
    sql = f"""
        SELECT a.id, a.name, a.town_city, sa2.sa2_code,
               ST_AsGeoJSON(ST_Transform(a.geom_display, 4326), 5)::json AS geometry,
               round(ST_Y(p)::numeric, 5)::float8 AS lat,
               round(ST_X(p)::numeric, 5)::float8 AS lng,
               r.quarter, r.bond_count, r.median, r.lower_quartile, r.upper_quartile
        FROM area_boundaries a
        {RENT_SA2_JOIN}
        CROSS JOIN LATERAL (
            SELECT ST_Transform(ST_PointOnSurface(a.geom_display), 4326) AS p
        ) pt
        LEFT JOIN LATERAL (
            SELECT quarter, bond_count, median_rent AS median, lower_quartile, upper_quartile
            FROM rent_bonds
            WHERE sa2_id = sa2.sa2_id AND dwelling_type = 'all' AND bedrooms = :bedrooms
              AND median_rent IS NOT NULL
              AND quarter > CAST(:quarter AS date) - make_interval(months => :months)
            ORDER BY quarter DESC
            LIMIT 1
        ) r ON true
        WHERE a.level = 'suburb' AND a.geom_display && {BBOX_2193_SQL}
        ORDER BY a.name, a.id
        LIMIT :limit
    """
    params = {
        **bbox_params(bbox),
        "bedrooms": bedrooms,
        "quarter": quarter,
        "months": RECENT_MONTHS,
        "limit": limit,
    }
    return db.execute(text(sql), params).mappings().all()


def suburb(db: Session, area_id: int) -> RowMapping | None:
    """One suburb and the SA2 its rent comes from (None for districts or unknown ids)."""
    sql = f"""
        SELECT a.id, a.name, a.town_city, sa2.sa2_code, sa2.sa2_id
        FROM area_boundaries a
        {RENT_SA2_JOIN}
        WHERE a.id = :id AND a.level = 'suburb'
    """
    return db.execute(text(sql), {"id": area_id}).mappings().first()


def rent_rows(db: Session, sa2_id: int, quarter: date) -> list[RowMapping]:
    """Per dwelling type + bedrooms: the newest quarter in the last 12 months that has
    a median (DISTINCT ON keeps the first row of each group = the newest)."""
    sql = """
        SELECT DISTINCT ON (dwelling_type, bedrooms)
               dwelling_type, bedrooms, quarter, bond_count, median_rent AS median,
               lower_quartile, upper_quartile
        FROM rent_bonds
        WHERE sa2_id = :sa2_id AND median_rent IS NOT NULL
          AND quarter > CAST(:quarter AS date) - make_interval(months => :months)
        ORDER BY dwelling_type, bedrooms, quarter DESC
    """
    params = {"sa2_id": sa2_id, "quarter": quarter, "months": RECENT_MONTHS}
    return db.execute(text(sql), params).mappings().all()


def rent_source(db: Session) -> RowMapping | None:
    sql = "SELECT name, publisher, url FROM meta_data_sources WHERE key = 'mbie_rent'"
    return db.execute(text(sql)).mappings().first()


def census_profile(db: Session, area_id: int) -> RowMapping | None:
    """The suburb's census sums, and where its household income sits among all suburbs.
    The window runs over every suburb before the outer WHERE picks this one."""
    sql = """
        SELECT * FROM (
            SELECT p.*,
                   CASE WHEN p.median_household_income IS NOT NULL THEN
                       percent_rank() OVER (
                           PARTITION BY p.median_household_income IS NOT NULL
                           ORDER BY p.median_household_income)
                   END AS income_rank
            FROM census_suburb_profile p
        ) t
        WHERE area_id = :id
    """
    return db.execute(text(sql), {"id": area_id}).mappings().first()
