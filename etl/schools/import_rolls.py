"""Import the MoE "Student rolls by school" workbook into school_rolls.

Usage:
    .venv/bin/python -m etl.schools.import_rolls data/raw/student-rolls-by-school-2010-2026.xlsx

The workbook has one sheet per year (1 July rolls). The sheets don't share a layout:
the title and header rows move, and columns are added, dropped and reordered
(Decile dropped in 2022, a third gender column added in 2023). So each column is
found BY ITS HEADER NAME, never by position.

How it works (safe to run again with a newer workbook):
1. Read every year sheet in Python.
2. In ONE transaction: empty the table and load all rows again.
A safety check stops the import if the workbook has much less data than the table.
"""

import re
import sys
import unicodedata
from datetime import date, datetime

import openpyxl

from etl.common import connect, update_data_source

MIN_RATIO = 0.8  # stop if the workbook has < 80% of the rows already loaded

TITLE_RE = re.compile(r"Student Roll by School as at (\d{1,2} \w+ \d{4})")

# Our column -> header name in the sheet (after normalise()). Some names appear
# twice (e.g. "Other" at ethnicity level 1 and level 2): the FIRST one is level 1.
COLUMNS = {
    "total": "Total",
    "international_students": "International Fee Paying",
    "ethnicity_european": "European/ Pākehā",
    "ethnicity_maori": "Māori",
    "ethnicity_pacific": "Pacific",
    "ethnicity_asian": "Asian",
    "ethnicity_melaa": "MELAA",
    "ethnicity_other": "Other",
}
REQUIRED = {"total"}
YEAR_LEVEL_RE = re.compile(
    r"Year (\d+)"
)  # "Year 1" … "Year 15" (roll by year level)  # a sheet without these columns stops the import


def normalise(value: object) -> str:
    """Header text without extra spaces; NFC so 'ā' always compares the same."""
    text = unicodedata.normalize("NFC", str(value or ""))
    return re.sub(r"\s+", " ", text).strip()


def to_int(value: object) -> int | None:
    """Cell -> int. '*' (suppressed) and blanks -> None."""
    if value is None or value == "*" or value == "":
        return None
    return int(value)


def read_sheet(ws, year_name: str) -> tuple[list[tuple], list[tuple], list[str]]:
    """One year sheet: rows (moe_number, year, roll_date, *COLUMNS), year-level rows
    (moe_number, year, year_level, students), and any problems."""
    problems: list[str] = []
    roll_date: date | None = None
    index: dict[str, int] | None = None
    level_index: dict[int, int] = {}
    rows: list[tuple] = []
    level_rows: list[tuple] = []

    for cells in ws.iter_rows(values_only=True):
        first = normalise(cells[0]) if cells else ""

        if index is None:  # still above the header row
            if m := TITLE_RE.search(first):
                roll_date = datetime.strptime(m.group(1), "%d %B %Y").date()
            if first == "School ID":
                headers = [normalise(c) for c in cells]
                index = {}
                for column, header in COLUMNS.items():
                    if header in headers:
                        index[column] = headers.index(header)  # first match
                    elif column in REQUIRED:
                        sys.exit(f"STOP: sheet {year_name} has no '{header}' column.")
                    else:
                        problems.append(f"{year_name}: no '{header}' column (left empty)")
                for i, header in enumerate(headers):
                    if (m := YEAR_LEVEL_RE.fullmatch(header)) and int(m[1]) not in level_index:
                        level_index[int(m[1])] = i
                if not level_index:
                    problems.append(f"{year_name}: no year-level columns")
            continue

        try:
            moe = int(cells[0])
        except (TypeError, ValueError):
            continue  # blank or note rows below the table
        if moe <= 0:
            continue  # e.g. -1 "Charter Schools not yet published"

        values = [to_int(cells[index[c]]) if c in index else None for c in COLUMNS]
        rows.append((moe, roll_date.year, roll_date, *values))
        for level, i in level_index.items():
            if students := to_int(cells[i]):
                level_rows.append((moe, roll_date.year, level, students))

    if roll_date is None or index is None:
        sys.exit(f"STOP: sheet {year_name} has no title date or no 'School ID' header.")
    if str(roll_date.year) != year_name.strip():
        problems.append(f"sheet {year_name} says {roll_date} in its title")
    return rows, level_rows, problems


def main(path: str) -> None:
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    rows: list[tuple] = []
    level_rows: list[tuple] = []
    problems: list[str] = []
    for ws in wb.worksheets:
        if not ws.title.strip().isdigit():
            continue  # notes / contents sheets
        sheet_rows, sheet_levels, sheet_problems = read_sheet(ws, ws.title)
        print(f"  {ws.title}: {len(sheet_rows)} schools")
        rows += sheet_rows
        level_rows += sheet_levels
        problems += sheet_problems
    wb.close()

    keys = [(r[0], r[1]) for r in rows]
    if len(keys) != len(set(keys)):
        sys.exit("STOP: a school appears twice in the same year.")
    print(f"Read {len(rows)} school-year rows.")
    for p in problems:
        print("  WARNING:", p)

    with connect() as conn:  # one transaction; commits at the end
        current = conn.execute("SELECT count(*) FROM school_rolls").fetchone()[0]
        if current and len(rows) < current * MIN_RATIO:
            sys.exit(
                f"STOP: workbook has {len(rows)} rows, table has {current}. Is the download broken?"
            )

        conn.execute("DELETE FROM school_rolls")
        with (
            conn.cursor() as cur,
            cur.copy(
                "COPY school_rolls (moe_number, year, roll_date, "
                + ", ".join(COLUMNS)
                + ") FROM STDIN"
            ) as copy,
        ):
            for row in rows:
                copy.write_row(row)

        conn.execute("DELETE FROM school_roll_year_levels")
        with (
            conn.cursor() as cur,
            cur.copy(
                "COPY school_roll_year_levels (moe_number, year, year_level, students) FROM STDIN"
            ) as copy,
        ):
            for row in level_rows:
                copy.write_row(row)

        years = sorted({r[1] for r in rows})
        update_data_source(conn, "moe_rolls", f"1 July {years[0]}–{years[-1]}", len(rows))

    print(
        f"Done: {len(rows)} rows loaded ({years[0]}–{years[-1]}), "
        f"{len(level_rows)} year-level rows."
    )


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
