"""SQL for /api/schools (Spring equivalent: a @Repository).

Each function runs one query through the request's SQLAlchemy session and returns
plain rows (dict-like). The router and the dashboard service never write SQL.
Plain SQL through text() rather than ORM models: these are PostGIS and window-function
queries, which read better as SQL. `:name` marks a bound parameter (never pasted into
the SQL text, so no SQL injection).
"""

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.core.geo import BBOX_2193_SQL, BBox, bbox_params

# --------------------------------------------------------------------- map and detail
SCHOOL_COLUMNS = """
    s.id, s.moe_number, s.name, s.school_type, s.level, s.authority, s.gender, s.eqi,
    s.roll, s.has_enrolment_scheme, s.street, s.suburb, s.city, s.phone, s.email,
    s.website, y.year_from, y.year_to,
    -- 6 decimal places is about 10 cm: enough, and smaller JSON
    round(ST_X(ST_Transform(s.geom, 4326))::numeric, 6)::float8 AS lng,
    round(ST_Y(ST_Transform(s.geom, 4326))::numeric, 6)::float8 AS lat
"""
SCHOOL_FROM = """
    FROM school_directory s
    LEFT JOIN school_years_taught y ON y.moe_number = s.moe_number
"""


def schools_in_bbox(
    db: Session, bbox: BBox, levels: list[str] | None, limit: int
) -> list[RowMapping]:
    """Open schools inside the box, by name. `&&` (boxes overlap) uses the GIST index."""
    sql = f"""
        SELECT {SCHOOL_COLUMNS} {SCHOOL_FROM}
        WHERE s.status = 'open'
          AND s.geom && {BBOX_2193_SQL}
          AND (CAST(:levels AS text[]) IS NULL OR s.level = ANY(:levels))
        ORDER BY s.name
        LIMIT :limit
    """
    params = {**bbox_params(bbox), "levels": levels, "limit": limit}
    return db.execute(text(sql), params).mappings().all()


def school_detail(db: Session, school_id: int) -> RowMapping | None:
    sql = f"""
        SELECT {SCHOOL_COLUMNS}, s.status, s.territorial_authority, s.sa2_code, s.roll_date,
               s.opened_on
        {SCHOOL_FROM}
        WHERE s.id = :id
    """
    return db.execute(text(sql), {"id": school_id}).mappings().first()


def school_exists(db: Session, school_id: int) -> bool:
    sql = "SELECT 1 FROM school_directory WHERE id = :id"
    return db.execute(text(sql), {"id": school_id}).first() is not None


def zone_summaries(db: Session, school_id: int) -> list[RowMapping]:
    sql = """
        SELECT id, name, approved_on, effective_from
        FROM school_zones WHERE school_id = :id ORDER BY name
    """
    return db.execute(text(sql), {"id": school_id}).mappings().all()


def zones_geojson(db: Session, school_id: int) -> list[RowMapping]:
    sql = """
        SELECT id, school_id, name, approved_on, effective_from,
               ST_AsGeoJSON(ST_Transform(geom, 4326), 6)::json AS geometry
        FROM school_zones WHERE school_id = :id ORDER BY name
    """
    return db.execute(text(sql), {"id": school_id}).mappings().all()


# --------------------------------------------------------------------- dashboard
def community(db: Session, school_id: int) -> RowMapping | None:
    """The school's directory facts, and where its EQI sits among all open schools.
    The window functions run over every school before the outer WHERE picks this one."""
    sql = """
        SELECT * FROM (
            SELECT s.id, s.roll, s.roll_date, s.international_students, s.eqi, s.donations,
                   s.has_enrolment_scheme, s.school_type, s.name, s.moe_number,
                   s.ethnicity_european AS european, s.ethnicity_maori AS maori,
                   s.ethnicity_pacific AS pacific, s.ethnicity_asian AS asian,
                   s.ethnicity_melaa AS melaa, s.ethnicity_other AS other,
                   -- share of schools with a lower EQI (fewer barriers)
                   CASE WHEN s.eqi IS NOT NULL THEN
                       percent_rank() OVER (PARTITION BY s.eqi IS NOT NULL ORDER BY s.eqi)
                   END AS eqi_rank,
                   -- share of schools with an EQI at or below this one (ties included)
                   CASE WHEN s.eqi IS NOT NULL THEN
                       cume_dist() OVER (PARTITION BY s.eqi IS NOT NULL ORDER BY s.eqi)
                   END AS eqi_cume
            FROM school_directory s
            WHERE s.status <> 'closed'
        ) t
        WHERE t.id = :id
    """
    return db.execute(text(sql), {"id": school_id}).mappings().first()


def roll_history(db: Session, school_id: int) -> list[RowMapping]:
    sql = """
        SELECT r.year, r.total AS roll
        FROM school_rolls r
        JOIN school_directory s ON s.moe_number = r.moe_number
        WHERE s.id = :id AND r.total IS NOT NULL
        ORDER BY r.year
    """
    return db.execute(text(sql), {"id": school_id}).mappings().all()


def roll_change(db: Session, school_id: int, years: int) -> RowMapping | None:
    """The roll in the latest year and `years` years before it (None if either is missing)."""
    sql = """
        WITH span AS (
            SELECT max(year) AS to_year, max(year) - :years AS from_year FROM school_rolls
        )
        SELECT span.from_year, span.to_year, f.total AS from_roll, t.total AS to_roll
        FROM school_directory s
        CROSS JOIN span
        JOIN school_rolls f ON f.moe_number = s.moe_number AND f.year = span.from_year
        JOIN school_rolls t ON t.moe_number = s.moe_number AND t.year = span.to_year
        WHERE s.id = :id AND f.total > 0 AND t.total IS NOT NULL
    """
    return db.execute(text(sql), {"id": school_id, "years": years}).mappings().first()


def rent_premium(db: Session, school_id: int) -> RowMapping | None:
    sql = "SELECT * FROM school_rent_premium WHERE school_id = :id"
    return db.execute(text(sql), {"id": school_id}).mappings().first()


def rent_inside_suburbs(db: Session, school_id: int) -> list[RowMapping]:
    sql = """
        SELECT a.name, r.rent
        FROM school_rent_areas r
        JOIN area_sa2 a ON a.id = r.sa2_id
        WHERE r.school_id = :id AND r.side = 'inside'
        ORDER BY r.rent DESC NULLS LAST, a.name
    """
    return db.execute(text(sql), {"id": school_id}).mappings().all()


def eqi_group(db: Session, eqi: int) -> str | None:
    """The EQI group (fewer / moderate / more barriers) in the latest funding year."""
    sql = """
        SELECT eqi_group FROM school_eqi_group_ranges
        WHERE funding_year = (SELECT max(funding_year) FROM school_eqi_group_ranges)
          AND :eqi BETWEEN min_eqi AND max_eqi
    """
    return db.execute(text(sql), {"eqi": eqi}).scalar()


def ncea_rates(db: Session, group: str | None) -> list[RowMapping]:
    """Per year and measure: the group's rate, and the rate for all groups together."""
    sql = """
        SELECT year, qualification,
               max(rate) FILTER (WHERE eqi_group = :group) AS group_rate,
               sum(attained)::float8 / sum(students) AS all_rate
        FROM school_ncea_by_eqi_group
        GROUP BY year, qualification
        ORDER BY year
    """
    return db.execute(text(sql), {"group": group}).mappings().all()


def ero_reviews(db: Session, school_id: int) -> list[RowMapping]:
    sql = """
        SELECT id, format, title, report_month, report_date, url, health_safety, parse_status
        FROM school_ero_reviews
        WHERE school_id = :id
        -- same month: import order (the report shown on ERO's page is imported first)
        ORDER BY coalesce(report_date, report_month) DESC NULLS LAST, id
    """
    return db.execute(text(sql), {"id": school_id}).mappings().all()


def ero_judgements(db: Session, review_id: int) -> list[RowMapping]:
    sql = """
        SELECT area, label, area_group, judgement, reason
        FROM school_ero_judgements WHERE review_id = :id ORDER BY position
    """
    return db.execute(text(sql), {"id": review_id}).mappings().all()


def zone_population(db: Session, school_id: int) -> RowMapping | None:
    sql = """
        SELECT census_year, age_from, age_to, children, area_kind, area_names,
               median_income, median_household_income, residents
        FROM school_zone_population WHERE school_id = :id
    """
    return db.execute(text(sql), {"id": school_id}).mappings().first()


def household_income_rank(db: Session, school_id: int) -> float | None:
    """Share of open schools whose area has a lower household income median."""
    sql = """
        SELECT r FROM (
            SELECT z.school_id,
                   percent_rank() OVER (ORDER BY z.median_household_income) AS r
            FROM school_zone_population z
            JOIN school_directory s ON s.id = z.school_id
            WHERE s.status <> 'closed' AND z.median_household_income IS NOT NULL
        ) t
        WHERE school_id = :id
    """
    return db.execute(text(sql), {"id": school_id}).scalar()


def data_source_url(db: Session, key: str) -> str | None:
    sql = "SELECT url FROM meta_data_sources WHERE key = :key"
    return db.execute(text(sql), {"key": key}).scalar()


def data_sources(db: Session, keys: list[str]) -> list[RowMapping]:
    """Credits for the given datasets, in the order of `keys`."""
    sql = """
        SELECT name, publisher, licence, url, source_version AS version
        FROM meta_data_sources WHERE key = ANY(:keys)
        ORDER BY array_position(CAST(:keys AS text[]), key)
    """
    return db.execute(text(sql), {"keys": keys}).mappings().all()
