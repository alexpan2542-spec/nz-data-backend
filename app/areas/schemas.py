"""Response models for /api/areas: suburbs on the map and the suburb panel."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, computed_field

from app.core.geo import FeatureCollectionBase, GeoJSONGeometry

Bedrooms = Literal["1", "2", "3", "4", "5+", "all"]
EthnicGroup = Literal["european", "maori", "pacific", "asian", "melaa", "other"]
SMALL_SAMPLE_BONDS = 10  # below this, a median jumps around a lot between quarters


# --------------------------------------------------------------------- rent
class Area(BaseModel):
    id: int  # area_boundaries.id (same id as the suburb items in /api/search-index)
    name: str  # "Hillcrest East"
    town_city: str | None  # the council that holds most of it: "Hamilton City"
    sa2_code: str | None  # the SA2 area the rent figures come from


class RentFigures(BaseModel):
    quarter: date
    bond_count: int | None
    median: int | None  # None = too few bonds for a reliable median
    lower_quartile: int | None
    upper_quartile: int | None

    @computed_field
    @property
    def small_sample(self) -> bool:
        """True when the median is based on few bonds: the UI shows 'use with care'."""
        return self.bond_count is not None and self.bond_count < SMALL_SAMPLE_BONDS


class AreaProperties(Area):
    # A point inside the area (not the centre, which can fall outside an L-shaped
    # suburb): where the map puts the area's rent dot or label.
    lat: float
    lng: float
    bedrooms: Bedrooms  # the bedrooms headline_rent is for ("3" by default)
    # The one rent shown on the map: all dwelling types, `bedrooms` bedrooms, the
    # newest quarter with a median in the last 12 months. None = no figure.
    headline_rent: RentFigures | None


class AreaFeature(BaseModel):
    type: Literal["Feature"] = "Feature"
    geometry: GeoJSONGeometry
    properties: AreaProperties


class AreaCollection(FeatureCollectionBase):
    quarter: date | None  # the latest quarter in the database
    features: list[AreaFeature]


class RentRow(RentFigures):
    """One line of a suburb's rent table, e.g. house, 3 bedrooms, $620."""

    dwelling_type: str  # "all", "house", "apartment", ... (a new source may add types)
    bedrooms: Bedrooms
    median: int  # rows without a median are left out


class RentSource(BaseModel):
    name: str
    publisher: str
    url: str | None
    note: str  # what the figures mean, to show under the table


# --------------------------------------------------------------------- census profile
class SuburbEthnicity(BaseModel):
    group: EthnicGroup
    label: str
    people: int
    percent: int  # of people who stated an ethnicity; groups add up to more than 100


class AgeGroup(BaseModel):
    label: str  # "Under 15", "15–29", "30–64", "65+"
    people: int
    percent: int  # of everyone; the groups add up to about 100


class SuburbProfile(BaseModel):
    """Who lives in the suburb (2023 Census)."""

    census_year: int
    residents: int | None  # rounded to 10
    age_groups: list[AgeGroup]  # youngest first; [] when hidden or too few people
    median_household_income: int | None  # $ a year, rounded to $100
    household_income_over_200k: bool
    # share of suburbs with a LOWER household median: 88 -> "higher than 88%"
    household_income_higher_than_percent: int | None
    degree_percent: int | None  # adults 15+ with a bachelor's degree or higher
    ethnicity: list[SuburbEthnicity]  # in the Ministry's order; [] when hidden
    owned_percent: int | None  # households living in a home they own (or a family trust owns)
    born_overseas_percent: int | None
    recent_arrivals_percent: int | None  # born overseas and in NZ less than 5 years
    crowded_percent: int | None  # households that need one or more bedrooms more


# --------------------------------------------------------------------- suburb panel
class SuburbDetail(BaseModel):
    """GET /api/areas/{id}: everything the suburb panel shows."""

    suburb: Area
    source: RentSource
    rows: list[RentRow]  # [] = no rent figures for this suburb in the last 12 months
    profile: SuburbProfile | None  # None = no census areas in the suburb
