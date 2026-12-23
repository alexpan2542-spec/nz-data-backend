"""Build the facts about the families living around each school (2023 Census).

Usage:
    .venv/bin/python -m etl.schools.build_zone_population

Run it after import_zones.py, build_school_years.py or import_census.py: it reads only
tables already in the database and rebuilds school_zone_population.

The area:
- A school with an enrolment zone: its zone (area_kind 'zone').
- A school without a zone: its own suburb (the SA2 it stands in) and the suburbs that
  touch it (area_kind 'nearby'; area_names lists them).

For each area:
- Children of the school's ages. The ages come from the year levels it REALLY teaches
  (school_years_taught: Berkley Normal Middle "Year 7-10" -> Years 7–8).
  Year N ≈ age N + 4, so Years 1–6 -> ages 5–10. The census gives 5-year groups
  (5–9, 10–14, 15–19); each is spread evenly over its five ages.
- Median household income (census household file) and median personal income of
  adults (15+): the census bands are added up over the area and the median is read
  from them (straight line inside the band it falls in). In the open top band we
  store its lower limit + 1: 200001 = "more than $200,000" (households), 100001 =
  "more than $100,000" (adults).
- Residents and school-age children (5–17).

Each SA1 counts by the share of its area inside the area (most SA1s are small and
fall wholly inside or outside). Suppressed counts ('c'): children count as 0 (the
SA1 is counted in suppressed_sa1); for income the SA1 is left out of both the count
and its base, so a hidden number can't pull a share down.
"""

from etl.census.bands import AGE_15_17, HOUSEHOLD_BANDS, median_from_bands
from etl.common import connect

CENSUS_YEAR = 2023
AGE_OF_YEAR_1 = 5
BANDS = [(5, 9), (10, 14), (15, 19)]  # age_05_09, age_10_14, age_15_19


def band_weights(age_from: int, age_to: int) -> list[float]:
    """Share of each 5-year band inside [age_from, age_to]: ages 5–10 -> [1.0, 0.2, 0.0]."""
    return [
        max(0, min(age_to, high) - max(age_from, low) + 1) / (high - low + 1) for low, high in BANDS
    ]


# One row per school: the area it uses. Zone first; no zone -> its suburb + neighbours.
AREAS_SQL = """
    CREATE TEMP TABLE stg_areas ON COMMIT DROP AS
    WITH schools AS (
        SELECT s.id, s.geom, y.year_from, y.year_to,
               EXISTS (SELECT 1 FROM school_zones z WHERE z.school_id = s.id) AS zoned
        FROM school_directory s
        JOIN school_years_taught y USING (moe_number)
        WHERE s.status <> 'closed'
    ),
    zones AS (
        SELECT s.id AS school_id, 'zone' AS area_kind, NULL::text[] AS area_names,
               ST_Union(z.geom) AS geom
        FROM schools s
        JOIN school_zones z ON z.school_id = s.id
        WHERE s.zoned AND (z.effective_from IS NULL OR z.effective_from <= current_date)
        GROUP BY s.id
    ),
    home AS (  -- the suburb each unzoned school stands in
        SELECT DISTINCT ON (s.id) s.id AS school_id, a.geom
        FROM schools s
        JOIN area_sa2 a ON ST_Intersects(a.geom, s.geom)
        WHERE NOT s.zoned
        ORDER BY s.id, a.id
    ),
    nearby AS (  -- that suburb and the suburbs touching it (a 10 m buffer closes slivers)
        SELECT h.school_id, 'nearby' AS area_kind,
               array_agg(a.name ORDER BY a.name) AS area_names,
               ST_Union(a.geom) AS geom
        FROM home h
        JOIN area_sa2 a ON ST_Intersects(a.geom, ST_Buffer(h.geom, 10))
        GROUP BY h.school_id
    )
    SELECT a.*, s.year_from, s.year_to
    FROM (SELECT * FROM zones UNION ALL SELECT * FROM nearby) a
    JOIN schools s ON s.id = a.school_id
"""

# Area-weighted sums over the SA1s in each area
SUMS_SQL = """
    WITH overlap AS (
        -- Zones: the share of each SA1's area inside the zone (zones cut through SA1s)
        SELECT a.school_id, s.sa1_code,
               CASE WHEN ST_Within(s.geom, a.geom) THEN 1.0
                    ELSE ST_Area(ST_Intersection(s.geom, a.geom)) / ST_Area(s.geom)
               END AS share
        FROM stg_areas a
        JOIN area_sa1 s ON ST_Intersects(s.geom, a.geom)
        WHERE a.area_kind = 'zone'
        UNION ALL
        -- Suburbs: SA1s sit inside suburbs, so an SA1 counts whole when a point inside
        -- it is in the suburbs (cutting big suburb shapes took > 10 minutes)
        SELECT a.school_id, s.sa1_code, 1.0
        FROM stg_areas a
        JOIN area_sa1 s ON ST_Intersects(ST_PointOnSurface(s.geom), a.geom)
        WHERE a.area_kind = 'nearby'
    ),
    counted AS (
        SELECT o.*, c.population, c.age_05_09, c.age_10_14, c.age_15_19, p.*,
               (c.population IS NOT NULL AND c.age_05_09 IS NOT NULL
                AND c.age_10_14 IS NOT NULL AND c.age_15_19 IS NOT NULL) AS ages_ok,
               -- usable for income only when no part is hidden
               (p.income_0_10k IS NOT NULL AND p.income_10_20k IS NOT NULL
                AND p.income_20_30k IS NOT NULL AND p.income_30_50k IS NOT NULL
                AND p.income_50_70k IS NOT NULL AND p.income_70_100k IS NOT NULL
                AND p.income_100k_up IS NOT NULL) AS income_ok,
               (p.hh_income_0_20k IS NOT NULL AND p.hh_income_20_30k IS NOT NULL
                AND p.hh_income_30_50k IS NOT NULL AND p.hh_income_50_70k IS NOT NULL
                AND p.hh_income_70_100k IS NOT NULL AND p.hh_income_100_150k IS NOT NULL
                AND p.hh_income_150_200k IS NOT NULL
                AND p.hh_income_200k_up IS NOT NULL) AS household_ok
        FROM overlap o
        LEFT JOIN census_sa1_ages c
               ON c.sa1_code = o.sa1_code AND c.census_year = %(year)s
        LEFT JOIN census_sa1_profile p
               ON p.sa1_code = o.sa1_code AND p.census_year = %(year)s
        WHERE o.share > 0.001
    )
    SELECT school_id,
           sum(share * coalesce(age_05_09, 0)), sum(share * coalesce(age_10_14, 0)),
           sum(share * coalesce(age_15_19, 0)),
           count(*), count(*) FILTER (WHERE age_05_09 IS NULL),
           sum(share * income_0_10k) FILTER (WHERE income_ok),
           sum(share * income_10_20k) FILTER (WHERE income_ok),
           sum(share * income_20_30k) FILTER (WHERE income_ok),
           sum(share * income_30_50k) FILTER (WHERE income_ok),
           sum(share * income_50_70k) FILTER (WHERE income_ok),
           sum(share * income_70_100k) FILTER (WHERE income_ok),
           sum(share * income_100k_up) FILTER (WHERE income_ok),
           sum(share * hh_income_0_20k) FILTER (WHERE household_ok),
           sum(share * hh_income_20_30k) FILTER (WHERE household_ok),
           sum(share * hh_income_30_50k) FILTER (WHERE household_ok),
           sum(share * hh_income_50_70k) FILTER (WHERE household_ok),
           sum(share * hh_income_70_100k) FILTER (WHERE household_ok),
           sum(share * hh_income_100_150k) FILTER (WHERE household_ok),
           sum(share * hh_income_150_200k) FILTER (WHERE household_ok),
           sum(share * hh_income_200k_up) FILTER (WHERE household_ok),
           sum(share * population) FILTER (WHERE ages_ok),
           sum(share * (age_05_09 + age_10_14 + %(age_15_17)s * age_15_19))
               FILTER (WHERE ages_ok)
    FROM counted
    GROUP BY school_id
"""


def main() -> None:
    with connect() as conn:  # one transaction
        conn.execute(AREAS_SQL)
        areas = {
            school_id: (kind, names, year_from, year_to)
            for school_id, kind, names, year_from, year_to in conn.execute(
                "SELECT school_id, area_kind, area_names, year_from, year_to FROM stg_areas"
            )
        }
        if not areas:
            raise SystemExit("No areas: run build_school_years.py and import_zones.py first.")
        conn.execute("CREATE INDEX ON stg_areas USING gist (geom)")
        conn.execute("ANALYZE stg_areas")  # a temp table has no statistics until now

        rows = []
        for r in conn.execute(SUMS_SQL, {"year": CENSUS_YEAR, "age_15_17": AGE_15_17}).fetchall():
            school_id, a1, a2, a3, sa1_count, suppressed = r[:6]
            incomes = r[6:13]
            household_counts = [c or 0.0 for c in r[13:21]]
            residents, school_age = r[21:23]
            kind, names, year_from, year_to = areas[school_id]
            age_from, age_to = year_from + AGE_OF_YEAR_1 - 1, year_to + AGE_OF_YEAR_1 - 1
            w1, w2, w3 = band_weights(age_from, age_to)
            income_counts = [c or 0.0 for c in incomes]
            rows.append(
                (
                    school_id,
                    CENSUS_YEAR,
                    age_from,
                    age_to,
                    w1 * a1 + w2 * a2 + w3 * a3,
                    sa1_count,
                    suppressed,
                    kind,
                    names,
                    sum(income_counts) or None,
                    median_from_bands(income_counts),
                    sum(household_counts) or None,
                    median_from_bands(household_counts, HOUSEHOLD_BANDS),
                    residents,
                    school_age,
                )
            )

        conn.execute("DELETE FROM school_zone_population")
        with (
            conn.cursor() as cur,
            cur.copy(
                "COPY school_zone_population (school_id, census_year, age_from, age_to, "
                "children, sa1_count, suppressed_sa1, area_kind, area_names, adults_income, "
                "median_income, households, "
                "median_household_income, residents, school_age_children) FROM STDIN"
            ) as copy,
        ):
            for row in rows:
                copy.write_row(row)
    zoned = sum(1 for r in rows if r[7] == "zone")
    print(
        f"Done: {len(rows)} schools ({zoned} by their zone, {len(rows) - zoned} by "
        f"their suburb and the suburbs around it)."
    )


if __name__ == "__main__":
    main()
