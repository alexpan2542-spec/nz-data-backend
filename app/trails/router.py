"""/api/trails endpoints (KiwiTrail, read-only): tracks, routes, 3D lines, regions.

Old KiwiTrail URL -> new URL (same JSON, except: an unknown id is a 404 now; the old
API answered null, [] or an empty FeatureCollection, or crashed with a 500):
    /track-info/{id}    -> /api/trails/tracks/{id}         (+ weather_url)
    /track-routes/{id}  -> /api/trails/tracks/{id}/routes
    /tracks/{id}/3d     -> /api/trails/tracks/{id}/3d
    /regions/{code}     -> /api/trails/regions/{code}
    (new)               -> /api/trails/regions              (the list, for the picker)
    /map                -> /api/trails/elevation-tiles

Search (step 11) replaces the old POST /search/gazetteer and POST /search/items:
    GET /api/trails/search?q=…   the search box's dropdown (tracks, huts, campsites,
                                 regions, suburbs, place names), as the user types
    GET /api/trails/items?…      tracks, huts and campsites in an area, page by page
    GET /api/trails/markers?…    all of them in a bbox at once, for the map markers
    GET /api/trails/facilities?… toilets, parking, viewpoints... and peaks in a bbox
                                 (OpenStreetMap), small context markers at zoom 13+

The detail page (DOC pages import, step 4):
    GET /api/trails/items/{type}/{id}   one track, hut or campsite + what we copied
                                        from its DOC page (text, photos we may show)
"""

import re
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.config import settings
from app.core.db import DbSession
from app.core.geo import bbox_from_text, bbox_params
from app.trails import repository
from app.trails.schemas import (
    CampsiteCategory,
    DocContent,
    DocPhoto,
    DocRelatedItem,
    Facility,
    FacilityType,
    GeoJSONObject,
    ItemDetail,
    ItemFilters,
    ItemMarker,
    ItemPage,
    ItemSummary,
    ItemType,
    RegionFeature,
    RegionSummary,
    SearchResult,
    TrackDetail,
    TrackGrade,
    TrackRoute,
)

Lat = Annotated[float | None, Query(ge=-90, le=90, description="Map centre: latitude")]
Lng = Annotated[float | None, Query(ge=-180, le=180, description="Map centre: longitude")]

router = APIRouter(prefix="/api/trails", tags=["trails"])


def require_track(db: DbSession, track_id: int) -> None:
    if not repository.track_exists(db, track_id):
        raise HTTPException(404, "Track not found")


@router.get("/tracks/{track_id}", response_model=TrackDetail)
def get_track(track_id: int, db: DbSession) -> TrackDetail:
    """A DOC walk: name, description, difficulty, time, links and its line."""
    row = repository.track_by_id(db, track_id)
    if row is None:
        raise HTTPException(404, "Track not found")
    return TrackDetail(**row)


@router.get("/tracks/{track_id}/routes", response_model=list[TrackRoute])
def get_track_routes(track_id: int, db: DbSession) -> list[TrackRoute]:
    """The track's lines (route 1, 2, ...), each with length, lowest and highest
    point, and heights every 10 m for the elevation chart."""
    require_track(db, track_id)
    return [TrackRoute(**r) for r in repository.routes_of_track(db, track_id)]


@router.get("/tracks/{track_id}/3d", response_model=GeoJSONObject)
def get_track_3d(track_id: int, db: DbSession) -> GeoJSONObject:
    """The track's lines in 3D: GeoJSON coordinates [lng, lat, height in m], a point
    every 10 m. Empty when there is no elevation data (e.g. Chatham Islands)."""
    require_track(db, track_id)
    return repository.track_3d(db, track_id)


@router.get("/regions", response_model=list[RegionSummary])
def list_regions(db: DbSession) -> list[RegionSummary]:
    """The 16 regions (+ "Area Outside Region"), by Stats NZ code."""
    return [RegionSummary(**r) for r in repository.regions(db)]


@router.get("/regions/{region_code}", response_model=RegionFeature)
def get_region(region_code: str, db: DbSession) -> GeoJSONObject:
    """A region's outline (to highlight it on the map), e.g. `03` = Waikato."""
    feature = repository.region_by_code(db, region_code)
    if feature is None:
        raise HTTPException(404, "Region not found")
    return feature


@router.get("/elevation-tiles", response_model=GeoJSONObject)
def get_elevation_tiles(db: DbSession) -> GeoJSONObject:
    """Outlines of the LINZ 8 m elevation tiles the heights come from (a check map)."""
    return repository.elevation_tiles(db)


def check_point(lat: float | None, lng: float | None) -> None:
    if (lat is None) != (lng is None):
        raise HTTPException(422, "Give both lat and lng, or neither")


def item_filters(
    grade: Annotated[
        list[TrackGrade] | None, Query(description="Tracks: any of these grades (repeat it)")
    ] = None,
    time_min_minutes: Annotated[
        int | None, Query(ge=0, description="Tracks: walking time from (minutes)")
    ] = None,
    time_max_minutes: Annotated[
        int | None, Query(gt=0, description="Tracks: walking time under (minutes)")
    ] = None,
    length_min_km: Annotated[
        float | None, Query(ge=0, description="Tracks: length from (km)")
    ] = None,
    length_max_km: Annotated[
        float | None, Query(gt=0, description="Tracks: length under (km)")
    ] = None,
    hut_bookable: Annotated[bool, Query(description="Huts: bookable ones only")] = False,
    campsite_category: Annotated[
        list[CampsiteCategory] | None,
        Query(description="Campsites: any of these categories (repeat it)"),
    ] = None,
) -> ItemFilters:
    """The filter panel's query params, the same for /items and /markers. A track's
    time and length are ranges: it matches a filter range when the two overlap."""
    for name, low, high in [
        ("time", time_min_minutes, time_max_minutes),
        ("length", length_min_km, length_max_km),
    ]:
        if low is not None and high is not None and low >= high:
            raise HTTPException(422, f"The {name} min must be less than its max")
    return ItemFilters(
        grades=grade or [],
        time_min_minutes=time_min_minutes,
        time_max_minutes=time_max_minutes,
        length_min_km=length_min_km,
        length_max_km=length_max_km,
        hut_bookable=hut_bookable,
        campsite_categories=campsite_category or [],
    )


Filters = Annotated[ItemFilters, Depends(item_filters)]


@router.get("/search", response_model=list[SearchResult])
def search(
    db: DbSession,
    q: Annotated[str, Query(min_length=2, max_length=100, description="What was typed")],
    lat: Lat = None,
    lng: Lng = None,
    limit: Annotated[int, Query(ge=1, le=20)] = 8,
) -> list[SearchResult]:
    """The search box's dropdown, as the user types: tracks, huts, campsites, regions,
    districts, suburbs and LINZ place names.

    Order: names where a word starts with the text (most important first: region,
    town, suburb, park, track, hut... stream; then nearer to lat/lng). If that finds
    fewer than `limit`, names with a typo follow ("tongariro crosing").
    Macrons and case don't matter, and "Mt" = "Mount".
    """
    check_point(lat, lng)
    rows = repository.search_word_start(db, q, lat, lng, limit)
    # Typos: only when there is room left, and from 3 letters (2 match too much)
    if len(rows) < limit and len(q.strip()) >= 3:
        found = [r["row_id"] for r in rows]
        rows += repository.search_typos(db, q, lat, lng, limit - len(rows), found)
    return [SearchResult(**r) for r in rows]


@router.get("/items", response_model=ItemPage)
def list_items(
    db: DbSession,
    filters: Filters,
    bbox: Annotated[
        str | None,
        Query(
            description="Area: minLng,minLat,maxLng,maxLat (the map view, or a "
            "place's bbox from /search)",
            examples=["175.5,-39.3,175.8,-39.0"],
        ),
    ] = None,
    lat: Lat = None,
    lng: Lng = None,
    radius_km: Annotated[
        float | None,
        Query(gt=0, le=100, description="Area: a circle around lat/lng (instead of bbox)"),
    ] = None,
    types: Annotated[list[ItemType] | None, Query(description="Default: all three")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ItemPage:
    """Tracks, huts and campsites in an area, one page at a time, with the total
    (for the result panel and its page buttons).

    The area is either `bbox`, or `radius_km` around `lat`/`lng` (e.g. 10 km around a
    peak picked in the search). Items with a card photo come first, items without
    one last. Inside each group: with `lat`/`lng`, the nearest first; without, by
    name. `types` can be repeated:
    `?types=track&types=hut`. The filters (grade, time, length, bookable huts,
    campsite category) are the same as on `/markers`.
    """  # fmt: skip
    check_point(lat, lng)
    if (bbox is None) == (radius_km is None):
        raise HTTPException(422, "Give the area as bbox, or as radius_km (with lat and lng)")
    if radius_km is not None and lat is None:
        raise HTTPException(422, "radius_km needs lat and lng")

    params: dict = {"lat": lat, "lng": lng, "types": types or ["track", "hut", "campsite"]}
    if bbox is not None:
        params |= bbox_params(bbox_from_text(bbox))
        area_sql = repository.IN_BBOX
    else:
        params["radius_m"] = radius_km * 1000
        area_sql = repository.IN_CIRCLE
    filter_sql, filter_params = repository.filters_sql(filters)
    area_sql += filter_sql
    params |= filter_params
    params["non_commercial"] = settings.show_non_commercial_photos  # card photos

    total = repository.count_items_in_area(db, area_sql, params)
    rows = repository.items_in_area(db, area_sql, params, page_size, (page - 1) * page_size)
    return ItemPage(
        items=[ItemSummary(**r) for r in rows], total=total, page=page, page_size=page_size
    )


# More than all of NZ has today (1,349 + 929 + 312): a safety limit, not a page size
MAX_MARKERS = 5000


@router.get("/markers", response_model=list[ItemMarker])
def list_markers(
    db: DbSession,
    filters: Filters,
    bbox: Annotated[
        str,
        Query(
            description="The map view: minLng,minLat,maxLng,maxLat",
            examples=["175.5,-39.3,175.8,-39.0"],
        ),
    ],
    types: Annotated[list[ItemType] | None, Query(description="Default: all three")] = None,
) -> list[ItemMarker]:
    """Every track, hut and campsite in the bbox, for the map's markers: the same
    items as `/items` with the same bbox and filters (the list shows them a page at
    a time). Only what a marker needs, no paging (safety limit 5,000)."""  # fmt: skip
    params: dict = {"lat": None, "lng": None, "types": types or ["track", "hut", "campsite"]}
    params |= bbox_params(bbox_from_text(bbox))
    filter_sql, filter_params = repository.filters_sql(filters)
    params |= filter_params
    params["non_commercial"] = settings.show_non_commercial_photos  # card photos
    rows = repository.markers_in_area(db, repository.IN_BBOX + filter_sql, params, MAX_MARKERS)
    return [ItemMarker(**r) for r in rows]


# ---------- Facilities and places ----------

# A zoom-13 view (~30 x 20 km) has tens of them; this only stops a huge bbox
MAX_FACILITIES = 1000
ALL_FACILITY_TYPES: list[str] = list(FacilityType.__args__)


@router.get("/facilities", response_model=list[Facility])
def list_facilities(
    db: DbSession,
    bbox: Annotated[
        str,
        Query(
            description="The map view: minLng,minLat,maxLng,maxLat",
            examples=["175.50,-39.25,175.62,-39.18"],
        ),
    ],
    types: Annotated[list[FacilityType] | None, Query(description="Default: all")] = None,
) -> list[Facility]:
    """Toilets, parking, viewpoints, drinking water, picnic sites, shelters and peaks
    in the bbox (OpenStreetMap data), for small context markers on the map. Not
    filtered by the item filters: they are not tracks, huts or campsites. Named ones
    first; at most 1,000."""
    params = bbox_params(bbox_from_text(bbox))
    rows = repository.facilities_in_bbox(db, params, types or ALL_FACILITY_TYPES, MAX_FACILITIES)
    return [Facility(**r) for r in rows]


# ---------- The detail page ----------

DOC_FILES = "https://www.doc.govt.nz/contentassets/"
DOC_HERO_SIZE = "https://www.doc.govt.nz/thumbs/hero/contentassets/"  # 919 px wide


def licence_name(licence: str) -> str:
    """'cc-by-nc-4.0' -> 'CC BY-NC 4.0', 'doc' -> 'DOC', 'cc0' -> 'CC0'."""
    if licence == "doc":
        return "DOC"
    if licence == "cc0":
        return "CC0"
    code, _, version = licence.removeprefix("cc-").rpartition("-")
    return f"CC {code.upper()} {version}"


def doc_photo(row) -> DocPhoto:
    url = row["url"]
    return DocPhoto(
        url=url,
        # DOC makes a 919 px copy of any file under /contentassets/ (checked on hero
        # and gallery photos): ~100 KB instead of a 1920 px original
        display_url=url.replace(DOC_FILES, DOC_HERO_SIZE, 1) if url.startswith(DOC_FILES) else url,
        alt=row["alt"],
        caption=row["caption"],
        credit=row["credit"],
        licence=row["licence"],
        licence_name=licence_name(row["licence"]),
        licence_url=row["licence_url"],
        may_crop="-nd" not in row["licence"],
    )


# A Commons thumbnail's width is in its URL (".../Name.jpg/640px-Name.jpg"; Commons
# rounds it to a standard step, e.g. 400 -> 500): change it for another size
COMMONS_WIDTH = re.compile(r"/\d+px-")


def commons_licence(name: str) -> tuple[str, str | None]:
    """'CC BY-SA 4.0' -> ('cc-by-sa-4.0', its creativecommons.org page);
    'CC0' -> ('cc0', ...); 'Public domain' -> ('public-domain', None)."""
    match = re.match(r"^cc[ -]by(-sa)?[ -](\d\.\d)", name, re.I)
    if match:
        kind = "by-sa" if match.group(1) else "by"
        return f"cc-{kind}-{match.group(2)}", (
            f"https://creativecommons.org/licenses/{kind}/{match.group(2)}/"
        )
    if name.lower().startswith("cc0"):
        return "cc0", "https://creativecommons.org/publicdomain/zero/1.0/"
    return "public-domain", None


def external_photo(row) -> DocPhoto:
    """A Commons photo (trail_external_photos) in the same shape as a DOC photo."""
    image = row["image_url"]
    code, licence_url = commons_licence(row["licence"])
    return DocPhoto(
        url=COMMONS_WIDTH.sub("/1280px-", image, count=1),
        display_url=COMMONS_WIDTH.sub("/960px-", image, count=1),
        alt=re.sub(r"\.(jpe?g|png)$", "", row["title"], flags=re.I),
        caption=None,
        credit=row["author"],
        licence=code,
        licence_name=row["licence"],
        licence_url=licence_url,
        may_crop=True,  # Commons has no "no derivatives" licences
        source="commons",
        source_url=row["page_url"],
    )


@router.get("/items/{item_type}/{item_id}", response_model=ItemDetail)
def get_item_detail(item_type: ItemType, item_id: int, db: DbSession) -> ItemDetail:
    """A track, hut or campsite for the detail page: our data + its DOC page.

    `doc` is null when we have no copy of the item's DOC page, or when the page is
    about something else (10 huts link to a "Te Urewera hut removals" page).
    Photos: only those we may show (no ©, no unknown licence; NC ones only while
    settings.show_non_commercial_photos). Alerts are not included: they are only on
    DOC's live page (`doc.url`).
    """
    row = repository.item_with_doc_page(db, item_type, item_id, settings.show_non_commercial_photos)
    if row is None:
        raise HTTPException(404, f"{item_type.capitalize()} not found")

    doc = None
    photos: list[DocPhoto] = []
    if row["link_id"] and row["page_type"] == item_type:
        related = [DocRelatedItem(**r) for r in row["related"]]
        found = repository.items_for_doc_urls(db, [r.url for r in related])
        for r in related:
            r.item_type, r.item_id = found.get(r.url.rstrip("/"), (None, None))
        photos = [
            doc_photo(p)
            for p in repository.photos_we_may_show(
                db, row["link_id"], settings.show_non_commercial_photos
            )
        ]
        doc = DocContent(
            url=row["doc_url"],
            copied_at=row["fetched_at"].isoformat() if row["fetched_at"] else None,
            place=row["place"],
            region=row["doc_region"],
            intro=row["intro"],
            booking_url=row["booking_url"],
            photos=photos,
            key_facts=row["key_facts"],
            highlights=row["highlights"],
            notices=row["notices"],
            sections=row["sections"],
            related=related,
            contact=row["contact"],
        )
    # No DOC photo we may show: photos from Wikimedia Commons, if any
    if not photos:
        photos = [external_photo(p) for p in repository.external_photos(db, item_type, row["key"])]
    return ItemDetail(
        type=item_type,
        id=row["id"],
        key=row["key"],
        name=row["name"],
        region=row["region"],
        lat=row["lat"],
        lng=row["lng"],
        thumbnail_url=row["thumbnail_url"],
        source_page_url=row["source_page_url"],
        photos=photos,
        doc=doc,
    )
