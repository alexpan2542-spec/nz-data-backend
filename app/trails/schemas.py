"""Response models for /api/trails (KiwiTrail).

The JSON keeps the old KiwiTrail API's field names (e.g. `geom_geojson` in a
track, `geojson` in a route, `elevations`), so the old frontend works with only new
URLs. Geometry is WGS84 (the trail tables store EPSG:4326), as GeoJSON straight from
PostGIS.
"""

from typing import Any, Literal

from pydantic import BaseModel

from app.core.geo import GeoJSONGeometry

# A GeoJSON object built by PostGIS (Feature or FeatureCollection): passed through.
GeoJSONObject = dict[str, Any]


class TrackDetail(BaseModel):
    """One DOC walk: the track page's header and its whole line."""

    id: int
    name: str
    introduction: str | None
    type: Literal["track"] = "track"
    lat: float  # a point on the track (for a marker), not its middle
    lng: float
    difficulty: str | None  # "Easiest", "Easy", "Intermediate", "Advanced", "Expert"
    completion_time: str | None  # as DOC writes it: "4 hr", "2-3 days"
    thumbnail_url: str | None
    source_page_url: str | None  # the walk's page on doc.govt.nz
    weather_url: str | None  # the nearest NIWA forecast widget (new: not in the old API)
    geom_geojson: GeoJSONObject  # {"type": "Feature", "geometry": ...}


class TrackRoute(BaseModel):
    """One line of a track (a track with branches has several), with its height
    profile for the chart."""

    id: int
    track_id: int
    name: str | None
    route_no: int  # 1, 2, 3... within the track
    length_m: int | None  # None: no elevation data there (e.g. Chatham Islands)
    elev_min: int | None
    elev_max: int | None
    # Height in metres every 10 m along the line; None where unknown (sea, no tile)
    elevations: list[int | None] | None
    geojson: GeoJSONObject  # Feature with properties {id, track_id}


class RegionSummary(BaseModel):
    region_code: str  # "01"
    region_name: str  # "Northland Region"


class RegionFeature(BaseModel):
    type: Literal["Feature"] = "Feature"
    geometry: GeoJSONGeometry
    properties: dict[str, Any]  # region_code, region_name, land_area, area_sq_km, ...


# ---------- Search (step 11) ----------

ItemType = Literal["track", "hut", "campsite"]
TrackGrade = Literal["Easiest", "Easy", "Intermediate", "Advanced", "Expert"]
CampsiteCategory = Literal["Great Walk", "Serviced", "Standard", "Basic", "Backcountry"]


class ItemFilters(BaseModel):
    """The filter panel's choices, shared by /items and /markers (so the list and
    the map always show the same items). Empty or None = that filter is off.

    Each filter narrows down only its own kind: track filters never hide huts or
    campsites. Within a list it's OR (any of these grades), between filters AND."""

    grades: list[TrackGrade] = []
    time_min_minutes: int | None = None
    time_max_minutes: int | None = None
    length_min_km: float | None = None
    length_max_km: float | None = None
    hut_bookable: bool = False
    campsite_categories: list[CampsiteCategory] = []


class SearchResult(BaseModel):
    """One row of the search dropdown (GET /api/trails/search)."""

    # What a click does: "item" -> open it on the map (GET /api/trails/tracks/{id} for
    # a track); "place" -> move the map there and list the items nearby.
    kind: Literal["item", "place"]
    # track, hut, campsite, region, district, suburb, or a LINZ type in snake_case
    # (national_park, peak, lake, stream, ...)
    type: str
    label: str  # the type for people: "Hut", "National Park"
    id: int  # the id in its own table (with `type`, unique: "track-12")
    name: str  # with macrons: "Taupō"
    context: str | None  # where it is: the region, or a suburb's city ("Hamilton City")
    lat: float  # where the map goes
    lng: float
    # Areas and tracks: [min_lng, min_lat, max_lng, max_lat], to fit the map to it.
    # None for a point (a hut, a peak): zoom to the point instead.
    bbox: list[float] | None


class ItemSummary(BaseModel):
    """One track, hut or campsite in the result list (GET /api/trails/items)."""

    type: ItemType
    id: int  # e.g. GET /api/trails/tracks/{id} for a track
    # Stable across data rebuilds (the id is not): user data (comments, ratings,
    # saves) points to (type, key). A track: its DOC link id; a hut or campsite: its
    # DOC asset id.
    key: str
    name: str
    region: str | None
    lat: float  # a point on it, for the marker
    lng: float
    difficulty: str | None  # tracks only: "Easy", "Intermediate, Advanced", ...
    completion_time: str | None  # tracks only, as DOC writes it: "4 hr", "2-3 days"
    thumbnail_url: str | None
    # No distance (dropped 2026-12-29): it was from the map's middle, not from the
    # user, so "2.3 km away" misled. lat/lng still sort the list nearest first.


class ItemMarker(BaseModel):
    """One track, hut or campsite as a map marker (GET /api/trails/markers): what
    the marker and the start of its detail page need, no more (no time, no
    distance), because a view of all NZ has ~2,500 of them."""

    type: ItemType
    id: int
    key: str  # stable across rebuilds (see ItemSummary)
    name: str
    region: str | None
    lat: float  # the marker point
    lng: float
    difficulty: str | None  # tracks only: the grade sign on the marker
    thumbnail_url: str | None  # the detail page's photo, at once


class ItemPage(BaseModel):
    """One page of the items in an area, and how many there are in total."""

    items: list[ItemSummary]
    total: int  # all pages together: pages = ceil(total / page_size)
    page: int
    page_size: int


# ---------- The detail page: an item + its DOC page (step 4 of the DOC import) ----------


class DocBlock(BaseModel):
    """One piece of a section, in page order."""

    kind: Literal["heading", "subheading", "paragraph", "list", "link"]
    text: str | None = None
    items: list[str] = []  # for a list
    url: str | None = None  # for a link


class DocSection(BaseModel):
    title: str  # "Getting there"
    blocks: list[DocBlock]


class DocNotice(BaseModel):
    title: str | None
    blocks: list[DocBlock]


class DocKeyFact(BaseModel):
    label: str | None  # "Category", "Distance"
    icon: str | None  # DOC's icon name: "Basic-bivvies", "One way", "Dogs0"
    category: str | None  # DOC's category name: "HutCategory", "Difficulty"
    text: str | None  # "20.2 km one way"
    items: list[str] = []  # a list fact: ["Car", "Campervan"]


class DocRelatedItem(BaseModel):
    group: str | None  # the heading above it on DOC's page: "Tracks to this hut"
    title: str
    url: str  # its DOC page
    place: str | None
    intro: str | None
    facts: dict[str, str]  # {"Duration": "8-10 hr return", "Difficulty": "Advanced"}
    thumbnail_url: str | None
    # The same place in our data, if we have it: the app can open it directly
    item_type: ItemType | None = None
    item_id: int | None = None


class DocContact(BaseModel):
    name: str | None  # the visitor centre
    phone: str | None
    hours_url: str | None


class DocPhoto(BaseModel):
    """A photo we may show. © and unknown-licence photos are never sent. From the
    item's DOC page, or (source "commons") from Wikimedia Commons when DOC has none."""

    url: str  # the original file (up to 1920 px)
    display_url: str  # DOC's 919 px version: the size for the detail page
    alt: str | None
    caption: str | None
    credit: str | None  # show it under the photo: "Ben Naley", "Jo Smith / DOC"
    licence: str  # doc | cc-by-4.0 | cc-by-nc-4.0 | ...
    licence_name: str  # for the credit line: "DOC", "CC BY-NC 4.0"
    licence_url: str | None
    # False for "no derivatives" (ND) licences: show the whole photo, don't crop it
    may_crop: bool
    source: Literal["doc", "commons"] = "doc"
    # The photo's own page at its source (Commons): link the credit to it
    source_url: str | None = None


class DocContent(BaseModel):
    """What we copied from the item's DOC page. The text is DOC's (CC BY 4.0): show
    `attribution` and link `url`, and `copied_at` (alerts are only on DOC's page)."""

    url: str | None  # the page on doc.govt.nz: credit link + live alerts
    attribution: str = "Source: Department of Conservation (CC BY 4.0)"
    copied_at: str | None  # when our copy was taken (ISO)
    place: str | None  # "Tongariro National Park"
    region: str | None
    intro: str | None
    booking_url: str | None
    photos: list[DocPhoto]  # the hero first
    key_facts: list[DocKeyFact]
    highlights: list[str]
    notices: list[DocNotice]
    sections: list[DocSection]
    related: list[DocRelatedItem]
    contact: DocContact | None


class ItemDetail(BaseModel):
    """GET /api/trails/items/{type}/{id}: one track, hut or campsite for the detail
    page. `doc` is None when we have no copy of its DOC page (DOC has none, or the
    page is about something else, e.g. a "hut removals" notice)."""

    type: ItemType
    id: int
    key: str  # stable across rebuilds (see ItemSummary)
    name: str
    region: str | None
    lat: float
    lng: float
    thumbnail_url: str | None
    source_page_url: str | None
    # The photos to show: the DOC page's (those we may show), or, when it has none,
    # photos from Wikimedia Commons (each with its own credit). doc.photos stays
    # DOC-only.
    photos: list[DocPhoto]
    doc: DocContent | None


FacilityType = Literal[
    "toilet", "parking", "viewpoint", "drinking_water", "picnic_site", "shelter", "peak"
]


class Facility(BaseModel):
    """One facility (toilet, parking...) or place (a peak) from OpenStreetMap, as a
    small map marker (GET /api/trails/facilities). Context only: not selectable."""

    id: int
    type: FacilityType
    name: str | None  # most toilets and car parks have none
    elevation: int | None  # metres, peaks only (when OSM has it)
    lat: float
    lng: float
