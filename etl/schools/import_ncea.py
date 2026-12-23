"""Import NZQA "NCEA attainment by School Equity Index group" into school_ncea_by_eqi_group.

Usage:
    .venv/bin/python -m etl.schools.import_ncea data/raw/nzqa-ncea-by-eqi-group-2025.csv

NZQA publishes no per-school results: this is context for the dashboard ("students at
schools like this one"). Only the typical-level rows are kept (Typical Level Flag = 1):
Level 2 in Year 12, Level 3 and University Entrance in Year 13. The rate is the
CUMULATIVE attainment rate (what NZQA reports as the headline).

Replaces the whole table in one transaction; safe to run again with a newer file.
"""

import csv
import os
import sys
from datetime import date

from etl.common import connect, update_data_source

QUALIFICATIONS = {
    "NCEA Level 2": "ncea_l2",
    "NCEA Level 3": "ncea_l3",
    "University Entrance": "ue",
}
GROUPS = {"Fewer": "fewer", "Moderate": "moderate", "More": "more"}


def read_rows(path: str) -> list[tuple]:
    rows = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if r["Typical Level Flag"] != "1":
                continue
            qualification = QUALIFICATIONS.get(r["Qualification"])
            group = GROUPS.get(r["School Equity Index Group"])
            if qualification is None or group is None:
                sys.exit(f"STOP: unknown qualification or group in row {r}")
            if r["Cohort Warning"]:
                print(f"  WARNING: cohort warning {r['Cohort Warning']!r} in {r}")
            rows.append(
                (
                    int(r["Academic Year"]),
                    qualification,
                    int(r["Year Level"]),
                    group,
                    int(r["Cumulative Year Attainment"]),
                    int(r["Total Student Count"]),
                    float(r["Cumulative Year Attainment Rate"]),
                )
            )
    return rows


def main(path: str) -> None:
    rows = read_rows(path)
    if not rows:
        sys.exit("STOP: no typical-level rows found. Is this the right file?")
    years = sorted({r[0] for r in rows})
    with connect() as conn:  # one transaction
        conn.execute("DELETE FROM school_ncea_by_eqi_group")
        with (
            conn.cursor() as cur,
            cur.copy(
                "COPY school_ncea_by_eqi_group "
                "(year, qualification, year_level, eqi_group, attained, students, rate) FROM STDIN"
            ) as copy,
        ):
            for row in rows:
                copy.write_row(row)
        file_date = date.fromtimestamp(os.path.getmtime(path)).isoformat()
        update_data_source(
            conn, "nzqa_ncea_eqi", f"{years[0]}–{years[-1]}, file date {file_date}", len(rows)
        )
    print(f"Done: {len(rows)} rows ({years[0]}–{years[-1]}).")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
