"""Build the year levels each school really teaches (school_years_taught).

Usage:
    .venv/bin/python -m etl.schools.build_school_years

Run it after import_schools.py or import_rolls.py: it reads only tables already in the
database. Run build_zone_population.py after it (zone population uses its ages).

Why: the MoE school type is the range a school is ALLOWED to teach, not what it
teaches. Berkley Normal Middle is "Restricted Composite (Year 7-10)", but its roll is
~380 Year 7, ~380 Year 8, ~20 Year 9 and no Year 10.

Rule (it only ever NARROWS the type's range, never widens it):
- Average students per year level over the last AVERAGE_YEARS 1 July rolls (a missing
  level counts as 0), so one odd year doesn't change a school's label.
- Walk in from each end of the type's range and drop an end level while either
  - it has fewer than END_SHARE of the next level in (and that level has at least
    MIN_INNER students: tiny schools have natural gaps, e.g. no Year 1s this year), or
  - it is empty and the school has at least MIN_ROLL_FOR_EMPTY students.
- Why not widen? Many Year 1–6 schools have a few Year 7s (kept back a year, or a
  special case). Parents choosing a school care about the range it offers.
Result on the 2024–2026 rolls: about 30 schools narrowed, e.g. Berkley -> Years 7–8,
Dilworth (Composite) -> 7–13, new schools still growing (St Ignatius -> 7–11).
"""

import re
from collections import defaultdict

from etl.common import connect

AVERAGE_YEARS = 3
END_SHARE = 0.1
MIN_INNER = 20
MIN_ROLL_FOR_EMPTY = 50

# Same rule as backend/app/school_years.py (keep them in step)
YEARS_BY_TYPE = {
    "Contributing": (1, 6),
    "Full Primary": (1, 8),
    "Intermediate": (7, 8),
    "Composite": (1, 15),
}
YEARS_IN_NAME = re.compile(r"\(Year (\d+)-(\d+)\)")
LAST_SCHOOL_YEAR = 13

LEVELS_SQL = """
    SELECT moe_number, year_level, sum(students)::float8 / %(years)s
    FROM school_roll_year_levels
    WHERE year > (SELECT max(year) - %(years)s FROM school_roll_year_levels)
      AND year_level <= %(last)s
    GROUP BY moe_number, year_level
"""


def type_range(school_type: str) -> tuple[int, int] | None:
    match = YEARS_IN_NAME.search(school_type)
    years = (int(match[1]), int(match[2])) if match else YEARS_BY_TYPE.get(school_type)
    return (years[0], min(years[1], LAST_SCHOOL_YEAR)) if years else None


def drop_end(end: float, inner: float, roll: float) -> bool:
    """Should an end level (avg `end` students, next level in `inner`) be dropped?"""
    if end == 0 and roll >= MIN_ROLL_FOR_EMPTY:
        return True
    return inner >= MIN_INNER and end < END_SHARE * inner


def taught_range(levels: dict[int, float], allowed: tuple[int, int]) -> tuple[int, int]:
    """Narrow `allowed` to the levels really taught.
    {7: 380, 8: 379, 9: 23} with (7, 10) -> (7, 8)."""
    low, high = allowed
    roll = sum(levels.values())
    changed = True
    while changed and high > low:
        changed = False
        if drop_end(levels.get(low, 0), levels.get(low + 1, 0), roll):
            low, changed = low + 1, True
        if high > low and drop_end(levels.get(high, 0), levels.get(high - 1, 0), roll):
            high, changed = high - 1, True
    return low, high


def main() -> None:
    with connect() as conn:  # one transaction
        levels: dict[int, dict[int, float]] = defaultdict(dict)
        for moe, level, students in conn.execute(
            LEVELS_SQL, {"years": AVERAGE_YEARS, "last": LAST_SCHOOL_YEAR}
        ):
            levels[moe][level] = students
        if not levels:
            raise SystemExit("No roll by year level: run import_rolls.py first.")

        rows = []
        for moe, school_type in conn.execute(
            "SELECT moe_number, school_type FROM school_directory WHERE status <> 'closed'"
        ):
            allowed = type_range(school_type)
            if allowed is None:  # e.g. Specialist School
                continue
            years = taught_range(levels[moe], allowed) if moe in levels else allowed
            source = "type" if years == allowed else "roll"
            rows.append((moe, *years, source, *allowed))

        conn.execute("DELETE FROM school_years_taught")
        with (
            conn.cursor() as cur,
            cur.copy(
                "COPY school_years_taught "
                "(moe_number, year_from, year_to, source, type_from, type_to) FROM STDIN"
            ) as copy,
        ):
            for row in rows:
                copy.write_row(row)
    narrowed = [r for r in rows if r[3] == "roll"]
    print(
        f"Done: {len(rows)} schools; {len(narrowed)} narrowed from their MoE type's "
        f"range by the roll."
    )


if __name__ == "__main__":
    main()
