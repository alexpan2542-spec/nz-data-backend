"""Import SA1 2023 boundaries and 2023 Census counts per SA1 (ages, income, education,
ethnicity, birthplace, years since arrival, tenure, crowding).

Usage:
    .venv/bin/python -m etl.census.import_census \\
        data/raw/statsnz-statistical-area-1-2023-generalised-SHP.zip \\
        data/raw/census-2023-sa1-wide.csv \\
        data/raw/census-2023-sa1-households-wide.csv

1. SA1 boundaries (Stats NZ Datafinder, WGS84 shapefile) -> area_sa1 (NZTM).
2. Stats NZ's "wide" census file for individuals (CEN23_TBT_012_WIDE_SA1.csv: one row
   per SA1, a column per topic × census year) -> census_sa1_ages and
   census_sa1_profile, 2023 only.
3. The household wide file (CEN23_TBT_011_WIDE_SA1.csv) -> household income, tenure
   and crowding, added to census_sa1_profile.

The wide files have 4 header rows (Variable, Category, Classification level, Subject
population) and then a row with the census year; columns are found by those labels,
never by position. 'c' = suppressed by Stats NZ (tiny areas) -> NULL.
All three tables are replaced in one transaction; a safety check stops the import when
the census areas don't match the boundaries.
"""

import csv
import os
import sys

from etl.common import connect, gdal_path, ogr_load, update_data_source

STAGING = "_stg_sa1"
CENSUS_YEAR = "2023"

# Our column -> (Variable label, Category label) in the wide file
AGE_COLUMNS = {
    "population": (
        "Census usually resident population count",
        "Census usually resident population count",
    ),
    "age_05_09": ("Age (5-year groups)", "5-9 years"),
    "age_10_14": ("Age (5-year groups)", "10-14 years"),
    "age_15_19": ("Age (5-year groups)", "15-19 years"),
    "age_0_14": ("Age (life cycle groups)", "Under 15 years"),
    "age_15_29": ("Age (life cycle groups)", "15-29 years"),
    "age_30_64": ("Age (life cycle groups)", "30-64 years"),
    "age_65_up": ("Age (life cycle groups)", "65 years and over"),
}

INCOME = "Total personal income"
QUAL = "Highest qualification"
ETH = "Ethnicity (total responses)"
BIRTH = "Birthplace (NZ born/overseas born)"
ARRIVAL = "Years since arrival in New Zealand"
PROFILE_COLUMNS = {
    "income_stated": (INCOME, "Total stated - total personal income"),
    "income_0_10k": (INCOME, "$10,000 or less"),
    "income_10_20k": (INCOME, "$10,001-$20,000"),
    "income_20_30k": (INCOME, "$20,001-$30,000"),
    "income_30_50k": (INCOME, "$30,001-$50,000"),
    "income_50_70k": (INCOME, "$50,001-$70,000"),
    "income_70_100k": (INCOME, "$70,001-$100,000"),
    "income_100k_up": (INCOME, "$100,001 or more"),
    "qual_stated": (QUAL, "Total stated - highest qualification"),
    "eth_stated": (ETH, "Total stated - ethnicity"),
    "eth_european": (ETH, "European"),
    "eth_maori": (ETH, "Māori"),
    "eth_pacific": (ETH, "Pacific Peoples"),
    "eth_asian": (ETH, "Asian"),
    "eth_melaa": (ETH, "Middle Eastern/Latin American/African"),
    "eth_other": (ETH, "Other ethnicity"),
    "birth_stated": (BIRTH, "Total stated - birthplace (NZ born/overseas born)"),
    "birth_overseas": (BIRTH, "Overseas born"),
}
# Bachelor's degree or higher: added up from these columns
DEGREE_CATEGORIES = [
    "Bachelor degree and Level 7 qualification",
    "Post-graduate and honours degrees",
    "Masters degree",
    "Doctorate degree",
]
# Overseas born and in NZ less than 5 years: added up from these columns
RECENT_ARRIVAL = ["Less than one year", "1 year", "2 years", "3 years", "4 years"]

HH_INCOME = "Total household income"
TENURE = "Tenure of household"
CROWDING = "Household crowding index"
HOUSEHOLD_COLUMNS = {
    "households_stated": (HH_INCOME, "Total stated - total household income"),
    "hh_income_0_20k": (HH_INCOME, "$20,000 or less"),
    "hh_income_20_30k": (HH_INCOME, "$20,001-$30,000"),
    "hh_income_30_50k": (HH_INCOME, "$30,001-$50,000"),
    "hh_income_50_70k": (HH_INCOME, "$50,001-$70,000"),
    "hh_income_70_100k": (HH_INCOME, "$70,001-$100,000"),
    "hh_income_100_150k": (HH_INCOME, "$100,001-$150,000"),
    "hh_income_150_200k": (HH_INCOME, "$150,001-$200,000"),
    "hh_income_200k_up": (HH_INCOME, "$200,001 or more"),
    "tenure_stated": (TENURE, "Total stated - tenure of household"),
    "crowd_stated": (CROWDING, "Total stated - household crowding index"),
    "crowded": (CROWDING, "Crowded"),
}
# Owned = owned or partly owned + held in a family trust (the family lives in its own home)
TENURE_OWNED = ["Dwelling owned or partly owned", "Dwelling held in a family trust"]

# Column order of the rows built below (must match the COPY column lists)
PROFILE_ORDER = [*PROFILE_COLUMNS, "qual_degree", "arrived_0_4", *HOUSEHOLD_COLUMNS, "tenure_owned"]


def to_int(value: str) -> int | None:
    return int(value) if value.lstrip("-").isdigit() else None  # 'c' -> None


def summed(row: list[str], columns: list[int]) -> int | None:
    """Sum of several columns; None when any part is hidden ('c')."""
    parts = [to_int(row[i]) for i in columns]
    return None if None in parts else sum(parts)


def column_finder(reader):
    """Read the 5 header rows; return a function (Variable, Category) -> column index
    for CENSUS_YEAR. Stops when a label isn't found exactly once."""
    variable, category, _level, _population, year = (next(reader) for _ in range(5))

    def column(var_label: str, cat_label: str) -> int:
        matches = [
            i
            for i, (v, c, y) in enumerate(zip(variable, category, year, strict=True))
            if v == var_label and c == cat_label and y == CENSUS_YEAR
        ]
        if len(matches) != 1:
            sys.exit(f"STOP: expected one column for {var_label} / {cat_label}, found {matches}")
        return matches[0]

    return column


def read_households(path: str) -> dict[str, tuple]:
    """SA1 code -> household values (HOUSEHOLD_COLUMNS order, then tenure_owned)."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        column = column_finder(reader)
        index = [column(*labels) for labels in HOUSEHOLD_COLUMNS.values()]
        owned = [column(TENURE, c) for c in TENURE_OWNED]
        return {
            row[0]: (*(to_int(row[i]) for i in index), summed(row, owned))
            for row in reader
            if row and row[0].isdigit()
        }


def read_individuals(path: str) -> tuple[list[tuple], list[tuple]]:
    """(age rows, profile rows without the household part), one of each per SA1."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        column = column_finder(reader)
        ages = [column(*labels) for labels in AGE_COLUMNS.values()]
        profile = [column(*labels) for labels in PROFILE_COLUMNS.values()]
        degree = [column(QUAL, c) for c in DEGREE_CATEGORIES]
        arrival = [column(ARRIVAL, c) for c in RECENT_ARRIVAL]
        age_rows, profile_rows = [], []
        year = int(CENSUS_YEAR)
        for row in reader:
            if not row or not row[0].isdigit():
                continue  # the "Total - New Zealand" row
            age_rows.append((row[0], year, *(to_int(row[i]) for i in ages)))
            profile_rows.append(
                (
                    row[0],
                    year,
                    *(to_int(row[i]) for i in profile),
                    summed(row, degree),
                    summed(row, arrival),
                )
            )
    return age_rows, profile_rows


def copy_rows(conn, table: str, columns: list[str], rows: list[tuple]) -> None:
    """Bulk-load rows with COPY (much faster than INSERT for 30,000+ rows)."""
    with conn.cursor() as cur, cur.copy(f"COPY {table} ({', '.join(columns)}) FROM STDIN") as cp:
        for row in rows:
            cp.write_row(row)


def main(zip_path: str, csv_path: str, households_path: str) -> None:
    ages, profile = read_individuals(csv_path)
    print(f"Read {len(ages)} SA1 areas from the census file.")
    households = read_households(households_path)
    missing_households = sum(1 for row in profile if row[0] not in households)
    print(
        f"Read {len(households)} SA1 areas from the household file "
        f"({missing_households} individuals' areas have no household row)."
    )
    if missing_households > len(profile) * 0.01:
        sys.exit("STOP: the two census files don't match. Same census year (2023)?")
    empty = (None,) * (len(HOUSEHOLD_COLUMNS) + 1)  # + tenure_owned
    profile = [row + households.get(row[0], empty) for row in profile]

    shp = gdal_path(zip_path)
    layer = os.path.basename(shp)[:-4]
    ogr_load(shp, STAGING, "-sql", f'SELECT "SA12023_V1" AS sa1_code FROM "{layer}"')

    with connect() as conn:  # one transaction
        shapes = conn.execute(
            f"SELECT count(*) FROM {STAGING} WHERE geom IS NOT NULL AND NOT ST_IsEmpty(geom)"
        ).fetchone()[0]
        codes_in_census = {r[0] for r in ages}
        codes_in_shapes = {r[0] for r in conn.execute(f"SELECT sa1_code FROM {STAGING}")}
        missing = codes_in_census - codes_in_shapes
        print(f"Read {shapes} SA1 shapes; census areas without a shape: {len(missing)}")
        if len(missing) > len(ages) * 0.01:
            sys.exit("STOP: census and boundaries don't match. Same SA1 year (2023)?")

        conn.execute("DELETE FROM area_sa1")
        conn.execute(
            f"""
            INSERT INTO area_sa1 (sa1_code, geom, source_version)
            SELECT sa1_code, ST_Multi(ST_CollectionExtract(ST_MakeValid(geom), 3)),
                   'SA1 2023 generalised'
            FROM {STAGING}
            WHERE geom IS NOT NULL AND NOT ST_IsEmpty(geom)
            """
        )
        conn.execute(f"DROP TABLE {STAGING}")

        year = int(CENSUS_YEAR)
        conn.execute("DELETE FROM census_sa1_ages WHERE census_year = %s", (year,))
        copy_rows(conn, "census_sa1_ages", ["sa1_code", "census_year", *AGE_COLUMNS], ages)
        conn.execute("DELETE FROM census_sa1_profile WHERE census_year = %s", (year,))
        copy_rows(conn, "census_sa1_profile", ["sa1_code", "census_year", *PROFILE_ORDER], profile)

        update_data_source(
            conn,
            "stats_census_2023",
            "2023 Census, SA1, CEN23_TBT_012 + CEN23_TBT_011",
            len(ages),
        )
    print(f"Done: {shapes} SA1 shapes, {len(ages)} census rows.")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2], sys.argv[3])
