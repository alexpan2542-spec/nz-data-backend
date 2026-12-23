"""Import MBIE rental bond data (detailed quarterly, by SA2) into rent_bonds.

Usage:
    .venv/bin/python -m etl.rent.import_rents data/raw/rent-quarterly-sa2.csv

Run import_sa2.py first. Keeps the latest 8 quarters (2 years) in the file and
removes older quarters from the table. Safe to run again with a newer file.

File quirks handled here: BOM; dates like '1/07/2026'; the text 'NULL' for missing
values; Location Id '-99' (all NZ) and 'NULL' (unknown area); unusual bedroom
values ('NA', '0', '5', '15'...) which are skipped.
"""

import csv
import sys
from collections import Counter
from datetime import date, datetime

from etl.common import connect, update_data_source

KEEP_QUARTERS = 8

DWELLING = {
    "ALL": "all",
    "House": "house",
    "Apartment": "apartment",
    "Flat": "flat",
    "Room": "room",
    "Boarding House": "boarding_house",
}
BEDROOMS = {"1": "1", "2": "2", "3": "3", "4": "4", "5+": "5+", "ALL": "all"}


def to_int(value: str) -> int | None:
    value = value.strip()
    return None if value in ("", "NULL") else round(float(value))


def to_quarter(value: str) -> date:
    return datetime.strptime(value.strip(), "%d/%m/%Y").date()


def main(path: str) -> None:
    skipped = Counter()
    rows = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            location = r["Location Id"].strip()
            if not location.isdigit():
                skipped["not an SA2 (-99 = all NZ, NULL = unknown)"] += 1
                continue
            dwelling = DWELLING.get(r["Dwelling Type"].strip())
            bedrooms = BEDROOMS.get(r["Number Of Beds"].strip())
            if dwelling is None or bedrooms is None:
                skipped["unusual dwelling type or bedrooms"] += 1
                continue
            rows.append(
                (
                    location,
                    to_quarter(r["TimeFrame"]),
                    dwelling,
                    bedrooms,
                    to_int(r["Total Bonds"]),
                    to_int(r["Median Rent"]),
                    to_int(r["Lower Quartile Rent"]),
                    to_int(r["Upper Quartile Rent"]),
                )
            )

    quarters = sorted({row[1] for row in rows})
    keep = set(quarters[-KEEP_QUARTERS:])
    rows = [row for row in rows if row[1] in keep]
    latest = max(keep)
    version = f"{latest.year} Q{(latest.month - 1) // 3 + 1}"
    print(f"Quarters in file: {len(quarters)}; keeping {min(keep)} to {latest} ({len(rows)} rows).")
    for reason, n in skipped.items():
        print(f"  skipped {n} rows: {reason}")

    with connect() as conn:  # one transaction
        conn.execute("""
            CREATE TEMP TABLE stg_rents (
                sa2_code text, quarter date, dwelling_type text, bedrooms text,
                bond_count int, median_rent int, lower_quartile int, upper_quartile int
            ) ON COMMIT DROP""")
        with conn.cursor().copy("COPY stg_rents FROM STDIN") as copy:
            for row in rows:
                copy.write_row(row)

        unknown = conn.execute("""
            SELECT count(DISTINCT sa2_code) FROM stg_rents r
            WHERE NOT EXISTS (SELECT 1 FROM area_sa2 a WHERE a.sa2_code = r.sa2_code)
        """).fetchone()[0]
        if unknown:
            print(f"  WARNING: {unknown} area codes not in sa2_areas (wrong SA2 version?), skipped")

        upserted = conn.execute("""
            INSERT INTO rent_bonds (sa2_id, quarter, dwelling_type, bedrooms, bond_count,
                                       median_rent, lower_quartile, upper_quartile)
            SELECT a.id, r.quarter, r.dwelling_type, r.bedrooms, r.bond_count,
                   r.median_rent, r.lower_quartile, r.upper_quartile
            FROM stg_rents r JOIN area_sa2 a ON a.sa2_code = r.sa2_code
            ON CONFLICT (sa2_id, quarter, dwelling_type, bedrooms) DO UPDATE SET
                bond_count = EXCLUDED.bond_count, median_rent = EXCLUDED.median_rent,
                lower_quartile = EXCLUDED.lower_quartile,
                upper_quartile = EXCLUDED.upper_quartile, imported_at = now()
        """).rowcount
        removed = conn.execute("DELETE FROM rent_bonds WHERE quarter < %s", (min(keep),)).rowcount
        update_data_source(conn, "mbie_rent", version, upserted)

    print(f"Done: {upserted} rows inserted or updated, {removed} old rows removed.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
