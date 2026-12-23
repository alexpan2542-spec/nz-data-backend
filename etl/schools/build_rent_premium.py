"""Build the rent premium of every school zone (school_rent_premium).

Usage:
    .venv/bin/python -m etl.schools.build_rent_premium

Run it after import_rents.py or import_zones.py: it only reads tables that are
already in the database and rebuilds two derived tables (migration 007).

Method (docs/school-dashboard-plan.md, phase 2):
- Zone: the school's current zone (not a future one). Open schools only.
- Rent per suburb (SA2 2019): 3 bedrooms, all dwelling types, over the last 4
  quarters, each quarter's median weighted by its number of new bonds. One quarter
  alone is too often suppressed (fewer than 5 bonds). A suburb with fewer than
  MIN_BONDS new tenancies in the year has no rent (e.g. 6 bonds gave $180 a week).
- Inside: suburbs with at least INSIDE_SHARE of their area in the zone.
- Outside: suburbs with less than OUTSIDE_SHARE in the zone whose centre is within
  NEAR_METRES of the zone. Suburbs in between (partly inside) are left out.
- Premium = median inside / median outside - 1, only with enough suburbs on both sides.
"""

from etl.common import connect

INSIDE_SHARE = 0.5
OUTSIDE_SHARE = 0.1
NEAR_METRES = 5000
RENT_MONTHS = 12
MIN_BONDS = 10  # new tenancies per suburb over RENT_MONTHS
MIN_INSIDE = 1  # suburbs with rent
MIN_OUTSIDE = 3

PARAMS = {
    "inside_share": INSIDE_SHARE,
    "outside_share": OUTSIDE_SHARE,
    "near": NEAR_METRES,
    "months": RENT_MONTHS,
    "min_bonds": MIN_BONDS,
    "min_inside": MIN_INSIDE,
    "min_outside": MIN_OUTSIDE,
}

AREAS_SQL = """
    INSERT INTO school_rent_areas (school_id, sa2_id, side, zone_share, rent, bonds)
    WITH zone AS (
        SELECT s.id AS school_id, ST_Union(z.geom) AS geom
        FROM school_directory s
        JOIN school_zones z ON z.school_id = s.id
        WHERE s.status <> 'closed'
          AND (z.effective_from IS NULL OR z.effective_from <= current_date)
        GROUP BY s.id
    ),
    rent AS (
        SELECT sa2_id,
               round(sum(median_rent * bond_count)::numeric / sum(bond_count))::int AS rent,
               sum(bond_count)::int AS bonds
        FROM rent_bonds
        WHERE dwelling_type = 'all' AND bedrooms = '3'
          AND median_rent IS NOT NULL AND bond_count > 0
          AND quarter > (SELECT max(quarter) FROM rent_bonds)
                        - make_interval(months => %(months)s)
        GROUP BY sa2_id
        HAVING sum(bond_count) >= %(min_bonds)s
    ),
    candidate AS (
        SELECT z.school_id, a.id AS sa2_id,
               ST_Area(ST_Intersection(a.geom, z.geom)) / ST_Area(a.geom) AS share,
               ST_DWithin(z.geom, ST_PointOnSurface(a.geom), %(near)s) AS near
        FROM zone z
        JOIN area_sa2 a ON ST_DWithin(a.geom, z.geom, %(near)s)
    )
    SELECT c.school_id, c.sa2_id,
           CASE WHEN c.share >= %(inside_share)s THEN 'inside' ELSE 'outside' END,
           c.share, r.rent, r.bonds
    FROM candidate c
    LEFT JOIN rent r USING (sa2_id)
    WHERE c.share >= %(inside_share)s OR (c.share < %(outside_share)s AND c.near)
"""

PREMIUM_SQL = """
    INSERT INTO school_rent_premium (
        school_id, rent_from, rent_to, inside_suburbs, outside_suburbs,
        inside_rent, outside_rent, premium)
    WITH span AS (
        SELECT max(quarter) AS rent_to,
               (max(quarter) - make_interval(months => %(months)s - 3))::date AS rent_from
        FROM rent_bonds
    ),
    per_school AS (
        SELECT school_id,
               count(rent) FILTER (WHERE side = 'inside')  AS n_in,
               count(rent) FILTER (WHERE side = 'outside') AS n_out,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY rent)
                   FILTER (WHERE side = 'inside')  AS rent_in,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY rent)
                   FILTER (WHERE side = 'outside') AS rent_out
        FROM school_rent_areas
        GROUP BY school_id
    ),
    enough AS (
        SELECT p.*, n_in >= %(min_inside)s AND n_out >= %(min_outside)s AS ok
        FROM per_school p
    )
    SELECT e.school_id, span.rent_from, span.rent_to, e.n_in, e.n_out,
           CASE WHEN ok THEN round(rent_in) END,
           CASE WHEN ok THEN round(rent_out) END,
           CASE WHEN ok THEN rent_in / rent_out - 1 END
    FROM enough e CROSS JOIN span
"""


def main() -> None:
    with connect() as conn:  # one transaction: the API never sees half a build
        conn.execute("DELETE FROM school_rent_premium")
        conn.execute("DELETE FROM school_rent_areas")
        areas = conn.execute(AREAS_SQL, PARAMS).rowcount
        schools = conn.execute(PREMIUM_SQL, PARAMS).rowcount
        row = conn.execute("""
            SELECT count(premium) AS ok,
                   round(100 * percentile_cont(0.5) WITHIN GROUP (ORDER BY premium))
                       AS median_pct,
                   round(100 * min(premium)) AS min_pct, round(100 * max(premium)) AS max_pct
            FROM school_rent_premium
        """).fetchone()
    print(f"Done: {schools} zoned schools, {areas} suburb links.")
    print(f"  With a premium: {row[0]} (median {row[1]}%, range {row[2]}% to {row[3]}%)")
    print(f"  Not enough rent data: {schools - row[0]}")


if __name__ == "__main__":
    main()
