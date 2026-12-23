"""Builds the school dashboard from the repository's rows (Spring equivalent: a @Service).

One request returns every section the school panel shows. A section is None when there
is no data for this school. Rules: facts from official sources, each with its source;
no overall "good / bad" score; ethnicity is shown as a fact only.
"""

import re
import unicodedata

from sqlalchemy import RowMapping
from sqlalchemy.orm import Session

from app.schools import repository
from app.schools.schemas import (
    Community,
    Eqi,
    EqiGroup,
    Ero,
    EroArea,
    EroCounts,
    EroReport,
    EthnicGroup,
    EthnicityShare,
    Ncea,
    NceaMeasure,
    NceaYear,
    OlderReport,
    RentPremium,
    RollChange,
    Rolls,
    RollYear,
    SchoolDashboard,
    Source,
    SuburbRent,
    ZonePopulation,
)

# Order and wording as the Ministry of Education uses them
ETHNIC_GROUPS: list[tuple[EthnicGroup, str]] = [
    ("european", "European"),
    ("maori", "Māori"),
    ("pacific", "Pacific"),
    ("asian", "Asian"),
    ("melaa", "Middle Eastern, Latin American and African"),
    ("other", "Other"),
]
GROWTH_YEARS = 5
# School types that teach NCEA (the rest stop at Year 10 or earlier)
NCEA_SCHOOL_TYPES = [
    "Composite",
    "Secondary (Year 7-15)",
    "Secondary (Year 9-15)",
    "Secondary (Year 11-15)",
]
# Schools the Ministry leaves out of the EQI groups: private schools (no EQI), Te Kura,
# and schools given the notional maximum EQI (activity centres, very small schools ...)
NOTIONAL_EQI = 569
NO_GROUP_SCHOOLS = ["Te Aho o Te Kura Pounamu"]
EQI_GROUP_LABELS = {
    "fewer": "schools with fewer barriers",
    "moderate": "schools with moderate barriers",
    "more": "schools with more barriers",
}
NCEA_MEASURES = [  # (key, label), in the order shown
    ("ncea_l2", "NCEA Level 2 by the end of Year 12"),
    ("ncea_l3", "NCEA Level 3 by the end of Year 13"),
    ("ue", "University Entrance by the end of Year 13"),
]
ERO_BASE = "https://www.ero.govt.nz"
OLDER_REPORTS_SHOWN = 5
JUDGEMENTS = ("excelling", "doing_well", "working_towards", "improvement_required")
# build_zone_population stores a median in an open top band as its limit + 1
TOP_INCOME_BAND = 100001  # adults: "$100,001 or more"
TOP_HOUSEHOLD_BAND = 200001  # households: "$200,001 or more"


def percent(share: float | None) -> int | None:
    return None if share is None else round(100 * share)


def ethnicity_shares(row: RowMapping) -> list[EthnicityShare]:
    roll = row["roll"]
    if not roll:
        return []
    shares = [
        EthnicityShare(
            group=group, label=label, students=row[group], percent=round(100 * row[group] / roll)
        )
        for group, label in ETHNIC_GROUPS
        if row[group] is not None
    ]
    return sorted(shares, key=lambda s: s.students, reverse=True)


def community(row: RowMapping) -> Community:
    eqi = None
    if row["eqi"] is not None:
        eqi = Eqi(
            value=row["eqi"],
            schools_with_fewer_barriers_percent=round(100 * row["eqi_rank"]),
            schools_with_more_barriers_percent=round(100 * (1 - row["eqi_cume"])),
        )
    roll, asian = row["roll"], row["asian"]
    return Community(
        roll=roll,
        roll_date=row["roll_date"],
        international_students=row["international_students"],
        ethnicity=ethnicity_shares(row),
        asian_percent=round(100 * asian / roll) if roll and asian is not None else None,
        eqi=eqi,
        donations=row["donations"],
    )


def rolls(db: Session, school_id: int) -> Rolls | None:
    history = [RollYear(**r) for r in repository.roll_history(db, school_id)]
    if not history:
        return None
    row = repository.roll_change(db, school_id, GROWTH_YEARS)
    change = None
    if row is not None:
        change = RollChange(
            **row, percent=round(100 * (row["to_roll"] - row["from_roll"]) / row["from_roll"])
        )
    return Rolls(history=history, change_5y=change)


def rent_premium(db: Session, school_id: int) -> RentPremium | None:
    row = repository.rent_premium(db, school_id)
    if row is None:
        return None
    ok = row["premium"] is not None
    return RentPremium(
        enough_data=ok,
        inside_rent=row["inside_rent"],
        outside_rent=row["outside_rent"],
        percent=round(100 * row["premium"]) if ok else None,
        inside_suburbs=[SuburbRent(**r) for r in repository.rent_inside_suburbs(db, school_id)],
        outside_suburb_count=row["outside_suburbs"],
        rent_from=row["rent_from"],
        rent_to=row["rent_to"],
    )


def eqi_group(db: Session, row: RowMapping) -> EqiGroup | None:
    if row["eqi"] is None or row["eqi"] >= NOTIONAL_EQI or row["name"] in NO_GROUP_SCHOOLS:
        return None
    return repository.eqi_group(db, row["eqi"])


def ncea(db: Session, row: RowMapping) -> Ncea | None:
    if row["school_type"] not in NCEA_SCHOOL_TYPES:
        return None
    url = repository.data_source_url(db, "nzqa_ncea_eqi")
    group = eqi_group(db, row)
    rates = repository.ncea_rates(db, group)
    if not rates or url is None:
        return None  # NZQA data not imported
    measures = [
        NceaMeasure(
            key=key,
            label=label,
            history=[
                NceaYear(
                    year=r["year"],
                    group_percent=percent(r["group_rate"]),
                    all_percent=round(100 * r["all_rate"]),
                )
                for r in rates
                if r["qualification"] == key
            ],
        )
        for key, label in NCEA_MEASURES
    ]
    return Ncea(
        eqi_group=group,
        group_label=EQI_GROUP_LABELS[group] if group else None,
        latest_year=max(r["year"] for r in rates),
        measures=measures,
        nzqa_url=url,
    )


def zone_population(db: Session, school_id: int, roll: int | None) -> ZonePopulation | None:
    found = repository.zone_population(db, school_id)
    if found is None:
        return None  # no year levels (e.g. a specialist school) or no census area
    children, residents = found["children"], found["residents"]
    income, household = found["median_income"], found["median_household_income"]
    has_residents = residents is not None and residents >= 1
    return ZonePopulation(
        area_kind=found["area_kind"],
        area_names=found["area_names"] or [],
        children=int(round(children, -1)),
        age_from=found["age_from"],
        age_to=found["age_to"],
        census_year=found["census_year"],
        roll=roll,
        roll_per_child=round(roll / children, 2) if roll and children >= 1 else None,
        residents=int(round(residents, -1)) if has_residents else None,
        median_household_income=None if household is None else int(round(household, -2)),
        household_income_over_200k=household is not None and household >= TOP_HOUSEHOLD_BAND,
        household_income_higher_than_percent=percent(
            repository.household_income_rank(db, school_id)
        ),
        median_income=None if income is None else int(round(income, -2)),
        income_over_100k=income is not None and income >= TOP_INCOME_BAND,
    )


def ero_slug(name: str) -> str:
    """'Ōtūmoetai College' -> 'otumoetai-college' (ERO ignores the slug; it's for people)."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-") or "school"


def latest_report(db: Session, review: RowMapping) -> EroReport:
    areas = [
        EroArea(
            area=j["area"],
            label=j["label"],
            group=j["area_group"],
            judgement=j["judgement"],
            reason=j["reason"],
        )
        for j in repository.ero_judgements(db, review["id"])
    ]
    # The importer only stores judgements for reports it fully parsed
    parsed = review["parse_status"] == "ok" and bool(areas)
    counts = (
        EroCounts(**{j: sum(a.judgement == j for a in areas) for j in JUDGEMENTS})
        if parsed
        else None
    )
    return EroReport(
        title=review["title"],
        report_date=review["report_date"],
        url=review["url"],
        health_safety=review["health_safety"],
        parsed=parsed,
        counts=counts,
        areas=areas if parsed else [],
    )


def ero(db: Session, school_id: int, row: RowMapping) -> Ero | None:
    reviews = repository.ero_reviews(db, school_id)
    if not reviews:
        return None
    new_format = [r for r in reviews if r["format"] == "school_report"]
    older = [
        OlderReport(title=r["title"], month=r["report_month"], url=r["url"])
        for r in reviews
        if r["format"] == "older"
    ]
    return Ero(
        latest_report=latest_report(db, new_format[0]) if new_format else None,
        older_reports=older[:OLDER_REPORTS_SHOWN],
        school_page_url=f"{ERO_BASE}/institution/{row['moe_number']}/{ero_slug(row['name'])}",
    )


def build_dashboard(db: Session, school_id: int) -> SchoolDashboard | None:
    """Every dashboard section for one school; None when the school doesn't exist."""
    row = repository.community(db, school_id)
    if row is None:
        return None
    roll_section = rolls(db, school_id)
    rent_section = rent_premium(db, school_id)
    ncea_section = ncea(db, row)
    ero_section = ero(db, school_id, row)
    zone_pop_section = zone_population(db, school_id, row["roll"])

    # Credits for the sections that have data, in the order they are shown
    keys = ["moe_schools"]
    keys += ["moe_rolls"] if roll_section else []
    keys += ["moe_zones", "mbie_rent"] if rent_section else []
    keys += ["nzqa_ncea_eqi", "moe_eqi_groups"] if ncea_section else []
    keys += ["stats_census_2023"] if zone_pop_section else []
    keys += ["ero_reviews"] if ero_section else []

    return SchoolDashboard(
        school_id=school_id,
        community=community(row),
        rolls=roll_section,
        rent_premium=rent_section,
        zone_population=zone_pop_section,
        ncea=ncea_section,
        ero=ero_section,
        sources=[Source(**s) for s in repository.data_sources(db, keys)],
    )
