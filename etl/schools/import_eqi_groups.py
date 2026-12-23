"""Import the MoE School Equity Index group ranges into school_eqi_group_ranges.

Usage:
    .venv/bin/python -m etl.schools.import_eqi_groups data/raw/EQI-Band-Group-Ranges-2026.xlsx

Reads the sheet "School EQI Group Ranges by Year": the funding year is written only on
the first row of each year, so it is carried down. Replaces the table each time.
"""

import sys

import openpyxl

from etl.common import connect, update_data_source

SHEET = "School EQI Group Ranges by Year"
GROUPS = {"Fewer": "fewer", "Moderate": "moderate", "More": "more"}


def read_rows(path: str) -> list[tuple]:
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    if SHEET not in wb.sheetnames:
        sys.exit(f"STOP: no sheet {SHEET!r}. Sheets: {wb.sheetnames}")
    rows, year = [], None
    for cells in wb[SHEET].iter_rows(values_only=True):
        first, name, low, high = (list(cells) + [None] * 4)[:4]
        if isinstance(first, (int, float)):
            year = int(first)
        group = GROUPS.get(str(name).strip()) if name else None
        if year is None or group is None:
            continue  # title, header and note rows
        rows.append((year, group, int(low), int(high)))
    wb.close()
    return rows


def main(path: str) -> None:
    rows = read_rows(path)
    years = sorted({r[0] for r in rows})
    if not rows or any(sum(1 for r in rows if r[0] == y) != 3 for y in years):
        sys.exit(f"STOP: expected 3 groups for every year, got {rows}")
    with connect() as conn:
        conn.execute("DELETE FROM school_eqi_group_ranges")
        with conn.cursor() as cur:
            cur.executemany("INSERT INTO school_eqi_group_ranges VALUES (%s, %s, %s, %s)", rows)
        update_data_source(
            conn, "moe_eqi_groups", f"funding years {years[0]}–{years[-1]}", len(rows)
        )
    print(f"Done: {len(rows)} ranges ({years[0]}–{years[-1]}).")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
