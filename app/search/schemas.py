"""Response models for /api/search-index.

The answer is a list of *groups* (cities, suburbs, schools; more later). Every group
has the same item shape, so the frontend can draw any group the same way, and adding a
group later does not change the response format.
"""

from typing import Literal

from pydantic import BaseModel

GroupType = Literal["city", "suburb", "school"]  # add new group types here


class SearchTag(BaseModel):
    """A small label in the dropdown. The API says what it *means* (kind + value);
    the frontend decides how it *looks* (e.g. a colour per kind/value)."""

    kind: str  # what the label is about: "years", "authority", "zone"
    value: str  # a stable code to style by: "public", "private", "zoned", "1-8", ...
    label: str  # the text to show: "Public", "Years 1–8"


class SearchItem(BaseModel):
    id: int  # the id for this group's detail endpoint (e.g. /api/schools/{id})
    name: str  # what the user searches and sees: "Hillcrest High School"
    subtitle: str  # second line in the dropdown: "Hillcrest, Hamilton"
    lat: float  # where to fly the map (for areas: a point inside the area)
    lng: float
    # Areas only: [min_lng, min_lat, max_lng, max_lat], so the map can fit the whole
    # area on screen. Left out for points (schools).
    bbox: tuple[float, float, float, float] | None = None
    tags: list[SearchTag] = []  # short facts, e.g. Years 9–13 · Public · Zoned


class SearchGroup(BaseModel):
    type: GroupType
    label: str  # heading in the dropdown: "Schools"
    items: list[SearchItem]


class SearchIndex(BaseModel):
    groups: list[SearchGroup]
