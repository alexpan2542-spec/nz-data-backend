"""Builds the suburb panel: rent table + who lives there (Spring equivalent: a @Service)."""

from sqlalchemy import RowMapping
from sqlalchemy.orm import Session

from app.areas import repository
from app.areas.schemas import (
    AgeGroup,
    Area,
    EthnicGroup,
    RentRow,
    RentSource,
    SuburbDetail,
    SuburbEthnicity,
    SuburbProfile,
)

# Display order for the rent table (the frontend shows rows as they come)
DWELLING_ORDER = ["all", "house", "apartment", "flat", "room", "boarding_house"]
BEDROOMS_ORDER = ["1", "2", "3", "4", "5+", "all"]
NOTE_RENT = (
    "Rent is the typical weekly rent for new tenancies (MBIE bond data), not current listings."
)

ETHNIC_GROUPS: list[tuple[EthnicGroup, str]] = [
    ("european", "European"),
    ("maori", "Māori"),
    ("pacific", "Pacific"),
    ("asian", "Asian"),
    ("melaa", "Middle Eastern, Latin American and African"),
    ("other", "Other"),
]
AGE_GROUPS = [  # Stats NZ's life-cycle groups
    ("age_0_14", "Under 15"),
    ("age_15_29", "15–29"),
    ("age_30_64", "30–64"),
    ("age_65_up", "65+"),
]
TOP_HOUSEHOLD_BAND = 200001  # the build stores a median in the open top band as its limit + 1
MIN_PEOPLE = 30  # below this a percent is too jumpy to show (a few people change it a lot)


# --------------------------------------------------------------------- rent
def place(items: list[str], value: str) -> int:
    """Position in the display order; unknown values go last."""
    return items.index(value) if value in items else len(items)


def rent_rows(db: Session, sa2_id: int | None) -> list[RentRow]:
    """The rent table for one suburb, in display order. The only place that knows
    where rent comes from (MBIE bonds per SA2): a new source changes this function."""
    quarter = repository.latest_quarter(db)
    if sa2_id is None or quarter is None:
        return []
    rows = [RentRow(**r) for r in repository.rent_rows(db, sa2_id, quarter)]
    return sorted(
        rows,
        key=lambda r: (place(DWELLING_ORDER, r.dwelling_type), place(BEDROOMS_ORDER, r.bedrooms)),
    )


def rent_source(db: Session) -> RentSource:
    source = repository.rent_source(db)
    return RentSource(
        name=source["name"] if source else "Rental bond data",
        publisher=source["publisher"] if source else "MBIE",
        url=source["url"] if source else None,
        note=NOTE_RENT,
    )


# --------------------------------------------------------------------- census profile
def share(part: float | None, whole: float | None) -> int | None:
    """Percent, or None when the base is unknown or too small."""
    if part is None or whole is None or whole < MIN_PEOPLE:
        return None
    return round(100 * part / whole)


def age_groups(row: RowMapping) -> list[AgeGroup]:
    total = row["age_total"]
    if total is None or total < MIN_PEOPLE:
        return []
    return [
        AgeGroup(label=label, people=row[col], percent=round(100 * row[col] / total))
        for col, label in AGE_GROUPS
    ]


def ethnicity(row: RowMapping) -> list[SuburbEthnicity]:
    stated = row["eth_stated"]
    if stated is None or stated < MIN_PEOPLE:
        return []
    return [
        SuburbEthnicity(
            group=group,
            label=label,
            people=row[f"eth_{group}"],
            percent=round(100 * row[f"eth_{group}"] / stated),
        )
        for group, label in ETHNIC_GROUPS
        if row[f"eth_{group}"]
    ]


def profile(db: Session, area_id: int) -> SuburbProfile | None:
    row = repository.census_profile(db, area_id)
    if row is None:
        return None
    income, residents, rank = row["median_household_income"], row["residents"], row["income_rank"]
    return SuburbProfile(
        census_year=row["census_year"],
        residents=None if residents is None else int(round(residents, -1)),
        age_groups=age_groups(row),
        median_household_income=None if income is None else int(round(income, -2)),
        household_income_over_200k=income is not None and income >= TOP_HOUSEHOLD_BAND,
        household_income_higher_than_percent=None if rank is None else round(100 * rank),
        degree_percent=share(row["qual_degree"], row["qual_stated"]),
        ethnicity=ethnicity(row),
        owned_percent=share(row["tenure_owned"], row["tenure_stated"]),
        born_overseas_percent=share(row["birth_overseas"], row["birth_stated"]),
        recent_arrivals_percent=share(row["arrived_0_4"], row["birth_stated"]),
        crowded_percent=share(row["crowded"], row["crowd_stated"]),
    )


# --------------------------------------------------------------------- panel
def build_suburb(db: Session, area_id: int) -> SuburbDetail | None:
    """Everything the suburb panel shows; None when it isn't a suburb."""
    row = repository.suburb(db, area_id)
    if row is None:
        return None
    return SuburbDetail(
        suburb=Area(
            id=row["id"], name=row["name"], town_city=row["town_city"], sa2_code=row["sa2_code"]
        ),  # fmt: skip
        source=rent_source(db),
        rows=rent_rows(db, row["sa2_id"]),
        profile=profile(db, area_id),
    )
