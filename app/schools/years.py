"""Which year levels a school teaches.

Shared by the school points on the map (a short "Y1–8" label under the icon) and the
search index (a "Years 1–8" tag), so both use the same rule.

The real range comes from school_years_taught (etl/schools/build_school_years.py: the
MoE type's range, narrowed by the roll by year level; Berkley Normal Middle is
"Year 7-10" by type but teaches Years 7–8). Callers pass it as `taught`. The type's
range below is the fallback for a school not in that table yet (e.g. a new school
with no roll). The ETL has a copy of this rule: keep them in step.
"""

import re

# Year levels for the MoE school types whose name doesn't include them
YEARS_BY_TYPE: dict[str, tuple[int, int]] = {
    "Contributing": (1, 6),
    "Full Primary": (1, 8),
    "Intermediate": (7, 8),
    "Composite": (1, 15),
}
YEARS_IN_NAME = re.compile(r"\(Year (\d+)-(\d+)\)")  # "Secondary (Year 9-15)"

# MoE counts secondary years up to 15, for students who stay on after Year 13.
# Parents know school as ending at Year 13, so we show that.
LAST_SCHOOL_YEAR = 13

Taught = tuple[int | None, int | None]


def year_range(school_type: str, taught: Taught = (None, None)) -> tuple[int, int] | None:
    """ "Full Primary" -> (1, 8); "Secondary (Year 9-15)" -> (9, 13).
    `taught` (from school_years_taught) wins when given.
    None for types without year levels (e.g. "Specialist School")."""
    if taught[0] is not None and taught[1] is not None:
        return taught[0], taught[1]
    match = YEARS_IN_NAME.search(school_type)
    years = (int(match[1]), int(match[2])) if match else YEARS_BY_TYPE.get(school_type)
    if years is None:
        return None
    return years[0], min(years[1], LAST_SCHOOL_YEAR)


def short_years(school_type: str, taught: Taught = (None, None)) -> str | None:
    """The label under a school's map icon: "Full Primary" -> "Y1–8"."""
    years = year_range(school_type, taught)
    return f"Y{years[0]}–{years[1]}" if years else None
