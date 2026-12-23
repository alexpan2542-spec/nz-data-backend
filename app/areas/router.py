"""/api/areas endpoints: suburbs on the map and the suburb panel."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from app.areas import repository
from app.areas.schemas import (
    AreaCollection,
    AreaFeature,
    AreaProperties,
    Bedrooms,
    RentFigures,
    SuburbDetail,
)
from app.areas.suburb import build_suburb
from app.core.db import DbSession
from app.core.geo import MAX_FEATURES, BBox, parse_bbox

router = APIRouter(prefix="/api/areas", tags=["areas"])

HEADLINE_FIELDS = ("quarter", "bond_count", "median", "lower_quartile", "upper_quartile")


@router.get("", response_model=AreaCollection)
def list_areas(
    bbox: Annotated[BBox, Depends(parse_bbox)],
    db: DbSession,
    bedrooms: Annotated[Bedrooms, Query()] = "3",
) -> AreaCollection:
    """Suburbs in the visible map area: outline, a point inside, and one headline rent
    for the map marker (all dwelling types, `bedrooms` bedrooms)."""
    quarter = repository.latest_quarter(db)
    rows = repository.suburbs_in_bbox(db, bbox, bedrooms, quarter, MAX_FEATURES + 1)
    features = []
    for r in rows[:MAX_FEATURES]:
        headline = RentFigures(**{k: r[k] for k in HEADLINE_FIELDS}) if r["quarter"] else None
        properties = AreaProperties(
            id=r["id"],
            name=r["name"],
            town_city=r["town_city"],
            sa2_code=r["sa2_code"],
            lat=r["lat"],
            lng=r["lng"],
            bedrooms=bedrooms,
            headline_rent=headline,
        )
        features.append(AreaFeature(geometry=r["geometry"], properties=properties))
    return AreaCollection(quarter=quarter, features=features, truncated=len(rows) > MAX_FEATURES)


@router.get("/{area_id}", response_model=SuburbDetail)
def get_suburb(area_id: int, db: DbSession) -> SuburbDetail:
    """Everything the suburb panel shows: who lives there (2023 Census) and the rent
    table (one row per dwelling type and bedrooms, each the newest figure from the
    last 12 months, with its quarter)."""
    suburb = build_suburb(db, area_id)
    if suburb is None:
        raise HTTPException(404, "Suburb not found")
    return suburb
