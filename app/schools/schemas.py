"""Response models for /api/schools (Spring equivalent: the DTO classes).

Facts only: the dashboard shows official numbers and where a school sits among all
schools (EQI, household income). It has no score that we make up ourselves.
"""

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, computed_field

from app.core.geo import FeatureCollectionBase, GeoJSONGeometry, PointGeometry
from app.schools import notes
from app.schools.years import short_years

Level = Literal["primary", "intermediate", "secondary", "composite", "other"]
ZoneStatus = Literal["zoned", "written_only", "no_zone"]
EthnicGroup = Literal["european", "maori", "pacific", "asian", "melaa", "other"]
Donations = Literal["may_request", "camp_only", "not_applicable"]
EqiGroup = Literal["fewer", "moderate", "more"]
Judgement = Literal["excelling", "doing_well", "working_towards", "improvement_required"]


# --------------------------------------------------------------------- map and detail
class SchoolProperties(BaseModel):
    id: int
    moe_number: int
    name: str
    school_type: str
    level: Level
    authority: str | None
    gender: str | None
    eqi: int | None
    roll: int | None
    has_enrolment_scheme: bool
    street: str | None
    suburb: str | None
    city: str | None
    phone: str | None
    email: str | None
    website: str | None
    # Real year levels (school_years_taught); only used to make `years`
    year_from: int | None = Field(default=None, exclude=True)
    year_to: int | None = Field(default=None, exclude=True)

    @computed_field
    @property
    def years(self) -> str | None:
        """Short year range for the map label: "Y1–8", "Y9–13" (None = no year levels)."""
        return short_years(self.school_type, (self.year_from, self.year_to))


class SchoolFeature(BaseModel):
    type: Literal["Feature"] = "Feature"
    geometry: PointGeometry
    properties: SchoolProperties


class SchoolCollection(FeatureCollectionBase):
    features: list[SchoolFeature]


class ZoneSummary(BaseModel):
    id: int
    name: str
    approved_on: date | None
    effective_from: date | None


class SchoolDetail(SchoolProperties):
    status: Literal["open", "proposed", "closed"]
    territorial_authority: str | None
    sa2_code: str | None
    roll_date: date | None
    opened_on: date | None
    lat: float
    lng: float
    zone_status: ZoneStatus
    zones: list[ZoneSummary]


class ZoneProperties(BaseModel):
    id: int
    school_id: int
    name: str
    approved_on: date | None
    effective_from: date | None


class ZoneFeature(BaseModel):
    type: Literal["Feature"] = "Feature"
    geometry: GeoJSONGeometry
    properties: ZoneProperties


class ZoneCollection(FeatureCollectionBase):
    features: list[ZoneFeature]


# --------------------------------------------------------------------- dashboard
class EthnicityShare(BaseModel):
    group: EthnicGroup
    label: str
    students: int
    percent: int  # of the roll, rounded; groups overlap (total response)


class Eqi(BaseModel):
    value: int
    # Share of schools (with an EQI) whose students face fewer barriers than this
    # school's: 23 -> "more barriers than 23% of schools".
    schools_with_fewer_barriers_percent: int
    # Share of schools whose students face MORE barriers (ties not counted):
    # shown as "better than 87%". 100 - fewer is wrong when many schools tie.
    schools_with_more_barriers_percent: int
    note: str = notes.EQI


class Community(BaseModel):
    roll: int | None
    roll_date: date | None
    international_students: int | None
    ethnicity: list[EthnicityShare]  # biggest group first; empty when not published
    ethnicity_note: str = notes.ETHNICITY
    asian_percent: int | None  # % of the roll who identify as Asian; None = not published
    eqi: Eqi | None  # None for private schools ("not applicable") and very new schools
    donations: Donations | None


class RollYear(BaseModel):
    year: int
    roll: int


class RollChange(BaseModel):
    from_year: int
    to_year: int
    from_roll: int
    to_roll: int
    percent: int  # rounded; negative = the roll went down


class Rolls(BaseModel):
    history: list[RollYear]  # oldest first; years with a suppressed roll are left out
    change_5y: RollChange | None  # None when either year is missing (e.g. a new school)
    note: str = notes.ROLLS


class SuburbRent(BaseModel):
    name: str
    rent: int | None  # None = too few new tenancies to give a figure


class RentPremium(BaseModel):
    enough_data: bool  # False: too few suburbs with rent inside or near the zone
    inside_rent: int | None
    outside_rent: int | None
    percent: int | None  # 12 = rent is 12% higher inside the zone; can be negative
    inside_suburbs: list[SuburbRent]  # the working: suburbs mostly inside the zone
    outside_suburb_count: int  # nearby suburbs outside the zone that have rent
    rent_from: date  # first quarter used
    rent_to: date  # last quarter used
    note: str = notes.RENT_PREMIUM


class NceaYear(BaseModel):
    year: int
    group_percent: int | None  # students at schools in this school's group
    all_percent: int  # students at all schools with an equity group


class NceaMeasure(BaseModel):
    key: Literal["ncea_l2", "ncea_l3", "ue"]
    label: str
    history: list[NceaYear]  # oldest first; the last one is the latest year


class Ncea(BaseModel):
    eqi_group: EqiGroup | None  # None: private schools and others without a group
    group_label: str | None  # "schools with moderate barriers"
    latest_year: int
    measures: list[NceaMeasure]
    note: str = notes.NCEA
    group_warning: str = notes.NCEA_GROUP_WARNING
    nzqa_url: str


class EroArea(BaseModel):
    area: str  # key, e.g. "attendance"
    label: str  # as printed in the report (area schools have Reading, Writing ...)
    group: Literal["conditions", "outcomes"]  # school conditions / outcomes for students
    judgement: Judgement
    reason: str | None


class EroCounts(BaseModel):
    excelling: int
    doing_well: int
    working_towards: int
    improvement_required: int


class EroReport(BaseModel):
    title: str  # "School Report November 2026"
    report_date: date | None
    url: str  # the PDF on ero.govt.nz
    health_safety: str | None  # "Meets expectation" / "Does not meet expectation"
    parsed: bool  # False: we couldn't read the judgements; the link still works
    counts: EroCounts | None
    areas: list[EroArea]  # report order; usually 14, more for area schools; [] if not parsed


class OlderReport(BaseModel):
    title: str
    month: date | None
    url: str


class Ero(BaseModel):
    latest_report: EroReport | None  # None: no new-format report yet
    older_reports: list[OlderReport]  # newest first, at most 5
    school_page_url: str
    note: str = notes.ERO


class ZonePopulation(BaseModel):
    """Facts about the families living in the school's area (2023 Census)."""

    # zone: its enrolment zone; nearby: no zone, so its suburb and the suburbs touching it
    area_kind: Literal["zone", "nearby"]
    area_names: list[str]  # the suburbs, for "nearby" (empty for a zone)
    children: int  # of the school's ages; rounded to the nearest 10
    age_from: int
    age_to: int
    census_year: int
    roll: int | None
    roll_per_child: float | None  # roll ÷ children, 2 decimals
    residents: int | None  # everyone living in the area, all ages; rounded to 10
    median_household_income: int | None  # $ a year, rounded to $100
    household_income_over_200k: bool  # in the top band: "more than $200,000"
    # Share of open schools whose area has a LOWER household median: 95 -> "higher than 95%"
    household_income_higher_than_percent: int | None
    median_income: int | None  # adults' personal income, $ a year, rounded to $100
    income_over_100k: bool  # the median is in the top band: "more than $100,000"
    note: str = notes.ZONE_POPULATION
    income_note: str = notes.INCOME


class Source(BaseModel):
    name: str
    publisher: str
    licence: str
    url: str
    version: str | None


class SchoolDashboard(BaseModel):
    school_id: int
    community: Community
    rolls: Rolls | None  # None when the school isn't in the roll returns (e.g. very new)
    rent_premium: RentPremium | None  # None when the school has no current zone
    zone_population: ZonePopulation | None  # None: no year levels or no census area
    ncea: Ncea | None  # None for schools that don't teach NCEA (primary, Year 7-10 ...)
    ero: Ero | None  # None when we have no ERO page for the school
    sources: list[Source]
