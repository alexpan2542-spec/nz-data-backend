"""Build census_suburb_profile: 2023 Census facts for each suburb.

Usage:
    .venv/bin/python -m etl.census.build_suburb_profile

Reads database tables only (run import_boundaries and import_census first). An SA1
belongs to the suburb that holds a point inside it (ST_PointOnSurface): SA1s are small
and sit inside suburbs, so no shape needs cutting.

Each topic only counts SA1s where none of its numbers are hidden by Stats NZ
('c' = NULL), in the numerator and the base alike, so a share never mixes known and
unknown counts.
"""

from etl.census.bands import AGE_15_17, HOUSEHOLD_BANDS, median_from_bands
from etl.common import connect

CENSUS_YEAR = 2023

HH_BANDS = [
    "hh_income_0_20k", "hh_income_20_30k", "hh_income_30_50k", "hh_income_50_70k",
    "hh_income_70_100k", "hh_income_100_150k", "hh_income_150_200k", "hh_income_200k_up",
]  # fmt: skip
ETHNIC = ["eth_european", "eth_maori", "eth_pacific", "eth_asian", "eth_melaa", "eth_other"]
AGE_GROUPS = ["age_0_14", "age_15_29", "age_30_64", "age_65_up"]
SCHOOL_AGE_KNOWN = ["population", "age_05_09", "age_10_14", "age_15_19"]
QUAL_KNOWN = ["qual_stated", "qual_degree"]
ETH_KNOWN = ["eth_stated", *ETHNIC]
BIRTH_KNOWN = ["birth_stated", "birth_overseas", "arrived_0_4"]
TENURE_KNOWN = ["tenure_stated", "tenure_owned"]
CROWD_KNOWN = ["crowd_stated", "crowded"]


def all_known(columns: list[str]) -> str:
    return " AND ".join(f"{c} IS NOT NULL" for c in columns)


def topic_sums(columns: list[str], known: list[str] | None = None) -> str:
    """sum(col) for each column, counting only SA1s where every `known` column is known."""
    known = known or columns
    return ", ".join(f"sum({c}) FILTER (WHERE {all_known(known)})" for c in columns)


SUMS_SQL = f"""
    WITH placed AS (
        SELECT a.id AS area_id, s.sa1_code
        FROM area_boundaries a
        JOIN area_sa1 s ON ST_Intersects(ST_PointOnSurface(s.geom), a.geom)
        WHERE a.level = 'suburb'
    )
    SELECT p.area_id, count(*),
           {topic_sums(["population"], SCHOOL_AGE_KNOWN)},
           sum(age_05_09 + age_10_14 + %(age_15_17)s * age_15_19)
               FILTER (WHERE {all_known(SCHOOL_AGE_KNOWN)}),
           {topic_sums(HH_BANDS)},
           {topic_sums(QUAL_KNOWN)},
           {topic_sums(ETH_KNOWN)},
           {topic_sums(BIRTH_KNOWN)},
           {topic_sums(TENURE_KNOWN)},
           {topic_sums(CROWD_KNOWN)},
           sum(age_0_14 + age_15_29 + age_30_64 + age_65_up)
               FILTER (WHERE {all_known(AGE_GROUPS)}),
           {topic_sums(AGE_GROUPS)}
    FROM placed p
    LEFT JOIN census_sa1_ages c
           ON c.sa1_code = p.sa1_code AND c.census_year = %(year)s
    LEFT JOIN census_sa1_profile f
           ON f.sa1_code = p.sa1_code AND f.census_year = %(year)s
    GROUP BY p.area_id
"""

COLUMNS = [
    "area_id", "census_year", "sa1_count", "residents", "school_age", "households",
    "median_household_income", *QUAL_KNOWN, *ETH_KNOWN, *BIRTH_KNOWN, *TENURE_KNOWN,
    *CROWD_KNOWN, "age_total", *AGE_GROUPS,
]  # fmt: skip


def main() -> None:
    with connect() as conn:  # one transaction
        rows = []
        for r in conn.execute(SUMS_SQL, {"year": CENSUS_YEAR, "age_15_17": AGE_15_17}):
            area_id, sa1_count, residents, school_age = r[:4]
            bands = [float(b or 0) for b in r[4:12]]
            rows.append(
                (
                    area_id,
                    CENSUS_YEAR,
                    sa1_count,
                    residents,
                    school_age,
                    round(sum(bands)) or None,
                    median_from_bands(bands, HOUSEHOLD_BANDS),
                    *r[12:],
                )
            )
        if not rows:
            raise SystemExit("No suburbs with census areas: run import_census first.")

        conn.execute("DELETE FROM census_suburb_profile")
        with (
            conn.cursor() as cur,
            cur.copy(f"COPY census_suburb_profile ({', '.join(COLUMNS)}) FROM STDIN") as copy,
        ):
            for row in rows:
                copy.write_row(row)
    print(f"Done: {len(rows)} suburbs.")


if __name__ == "__main__":
    main()
