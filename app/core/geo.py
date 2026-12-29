"""Shared pieces for map endpoints: input parsing and GeoJSON models.

Conventions:
- Input areas are `bbox=minLng,minLat,maxLng,maxLat` (WGS84).
- Output is GeoJSON with coordinates in [lng, lat] order (RFC 7946).
- Geometry is stored in NZTM (EPSG:2193), so SQL converts at the edges.
"""

from typing import Annotated, Any, Literal

from fastapi import HTTPException, Query
from pydantic import BaseModel

MAX_FEATURES = 2000  # most features one map-layer request returns

BBox = tuple[float, float, float, float]


def parse_bbox(
    bbox: Annotated[
        str,
        Query(
            description="Visible map area: minLng,minLat,maxLng,maxLat (WGS84)",
            examples=["175.20,-37.83,175.33,-37.73"],  # Hamilton
        ),
    ],
) -> BBox:
    """FastAPI dependency: the `bbox` query parameter as 4 checked numbers."""
    return bbox_from_text(bbox)


def bbox_from_text(bbox: str) -> BBox:
    """The text minLng,minLat,maxLng,maxLat -> 4 checked numbers (422 if wrong)."""
    try:
        min_lng, min_lat, max_lng, max_lat = (float(v) for v in bbox.split(","))
    except ValueError:
        raise HTTPException(422, "bbox must be 4 numbers: minLng,minLat,maxLng,maxLat") from None
    if not (min_lng < max_lng and min_lat < max_lat):
        raise HTTPException(422, "bbox min values must be smaller than max values")
    if not (-180 <= min_lng and max_lng <= 180 and -90 <= min_lat and max_lat <= 90):
        raise HTTPException(422, "bbox is outside valid longitude/latitude ranges")
    return min_lng, min_lat, max_lng, max_lat


def bbox_params(bbox: BBox) -> dict[str, float]:
    """The bbox as named SQL parameters (:min_lng, :min_lat, :max_lng, :max_lat)."""
    return dict(zip(("min_lng", "min_lat", "max_lng", "max_lat"), bbox, strict=True))


# SQL: the bbox parameters as an NZTM box, so the GIST index on geom can be used
BBOX_2193_SQL = "ST_Transform(ST_MakeEnvelope(:min_lng, :min_lat, :max_lng, :max_lat, 4326), 2193)"


class PointGeometry(BaseModel):
    type: Literal["Point"] = "Point"
    coordinates: tuple[float, float]  # [lng, lat]: GeoJSON order is lng first!


class FeatureCollectionBase(BaseModel):
    type: Literal["FeatureCollection"] = "FeatureCollection"
    truncated: bool = False  # True when more than MAX_FEATURES matched: zoom in


# Polygons come straight from PostGIS (ST_AsGeoJSON) as dicts: no need to model every ring.
GeoJSONGeometry = dict[str, Any]
