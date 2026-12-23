"""/api/schools endpoints (Spring equivalent: a @RestController).

Thin on purpose: read the request, call the repository or the dashboard service,
turn "not found" into a 404, and return a response model.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.db import DbSession
from app.core.geo import MAX_FEATURES, BBox, PointGeometry, parse_bbox
from app.schools import repository
from app.schools.dashboard import build_dashboard
from app.schools.schemas import (
    Level,
    SchoolCollection,
    SchoolDashboard,
    SchoolDetail,
    SchoolFeature,
    SchoolProperties,
    ZoneCollection,
    ZoneFeature,
    ZoneProperties,
    ZoneSummary,
)

router = APIRouter(prefix="/api/schools", tags=["schools"])


def not_found(school_id: int) -> HTTPException:
    return HTTPException(404, f"School {school_id} not found")


@router.get("", response_model=SchoolCollection)
def list_schools(
    bbox: Annotated[BBox, Depends(parse_bbox)],
    db: DbSession,
    level: Annotated[
        list[Level] | None, Query(description="Filter by level; repeat for several")
    ] = None,
) -> SchoolCollection:
    """Open schools inside the visible map area, as GeoJSON points."""
    # Ask for one more than we return: if it comes back, the result was cut
    rows = repository.schools_in_bbox(db, bbox, level, MAX_FEATURES + 1)
    features = []
    for row in rows[:MAX_FEATURES]:
        props = dict(row)
        point = PointGeometry(coordinates=(props.pop("lng"), props.pop("lat")))
        features.append(SchoolFeature(geometry=point, properties=SchoolProperties(**props)))
    return SchoolCollection(features=features, truncated=len(rows) > MAX_FEATURES)


@router.get("/{school_id}", response_model=SchoolDetail)
def get_school(school_id: int, db: DbSession) -> SchoolDetail:
    """Full details of one school, its zone status and its zones (without shapes)."""
    row = repository.school_detail(db, school_id)
    if row is None:
        raise not_found(school_id)
    zones = [ZoneSummary(**z) for z in repository.zone_summaries(db, school_id)]
    if zones:
        zone_status = "zoned"
    elif row["has_enrolment_scheme"]:
        zone_status = "written_only"  # MoE describes the zone in words only
    else:
        zone_status = "no_zone"  # open enrolment
    return SchoolDetail(**row, zone_status=zone_status, zones=zones)


@router.get("/{school_id}/zones", response_model=ZoneCollection)
def get_school_zones(school_id: int, db: DbSession) -> ZoneCollection:
    """The school's enrolment zone polygons, as GeoJSON (empty if it has none)."""
    if not repository.school_exists(db, school_id):
        raise not_found(school_id)
    features = []
    for row in repository.zones_geojson(db, school_id):
        props = dict(row)
        geometry = props.pop("geometry")
        features.append(ZoneFeature(geometry=geometry, properties=ZoneProperties(**props)))
    return ZoneCollection(features=features)


@router.get("/{school_id}/dashboard", response_model=SchoolDashboard)
def get_school_dashboard(school_id: int, db: DbSession) -> SchoolDashboard:
    """Everything the school panel's dashboard shows, in one request."""
    dashboard = build_dashboard(db, school_id)
    if dashboard is None:
        raise not_found(school_id)
    return dashboard
