"""/api/schools: school points, details and zone polygons."""

import pytest

from app.schools.years import short_years
from tests.conftest import HAMILTON_BBOX, first_id, school_id


@pytest.mark.needs_data
def test_schools_in_hamilton_returns_geojson(client):
    response = client.get("/api/schools", params={"bbox": HAMILTON_BBOX})
    assert response.status_code == 200
    data = response.json()
    assert data["type"] == "FeatureCollection"
    assert data["truncated"] is False
    assert len(data["features"]) > 30  # Hamilton has about 60 schools

    feature = data["features"][0]
    lng, lat = feature["geometry"]["coordinates"]
    assert 175.20 <= lng <= 175.33 and -37.83 <= lat <= -37.73  # lng first, inside the bbox
    assert feature["properties"]["level"] in {
        "primary",
        "intermediate",
        "secondary",
        "composite",
        "other",
    }


@pytest.mark.needs_data
def test_level_filter(client):
    params = {"bbox": HAMILTON_BBOX, "level": ["secondary", "intermediate"]}
    data = client.get("/api/schools", params=params).json()
    levels = {f["properties"]["level"] for f in data["features"]}
    assert levels == {"secondary", "intermediate"}


def test_unknown_level_is_rejected(client):
    response = client.get("/api/schools", params={"bbox": HAMILTON_BBOX, "level": "university"})
    assert response.status_code == 422


def test_bbox_in_the_sea_returns_no_schools(client):
    data = client.get("/api/schools", params={"bbox": "170,-40,170.1,-39.9"}).json()
    assert data["features"] == []


@pytest.mark.parametrize(
    "bbox",
    [
        "175.2,-37.8,175.3",  # only 3 numbers
        "abc,-37.8,175.3,-37.7",  # not a number
        "175.3,-37.8,175.2,-37.7",  # min lng > max lng
        "175.2,-95,175.3,-37.7",  # latitude out of range
    ],
)
def test_bad_bbox_is_rejected(client, bbox):
    assert client.get("/api/schools", params={"bbox": bbox}).status_code == 422


def test_missing_bbox_is_rejected(client):
    assert client.get("/api/schools").status_code == 422


@pytest.mark.needs_data
def test_school_detail_with_zone(client, db):
    sid = school_id(db, "Hamilton Boys' High School")
    data = client.get(f"/api/schools/{sid}").json()
    assert data["name"] == "Hamilton Boys' High School"
    assert data["level"] == "secondary"
    assert data["zone_status"] == "zoned"
    assert len(data["zones"]) >= 1
    assert "geometry" not in data["zones"][0]  # shapes come from /zones


@pytest.mark.needs_data
def test_school_detail_without_zone(client, db):
    sid = first_id(
        db,
        """SELECT id FROM school_directory
           WHERE territorial_authority = 'Hamilton City' AND status = 'open'
             AND NOT has_enrolment_scheme ORDER BY id LIMIT 1""",
    )
    data = client.get(f"/api/schools/{sid}").json()
    assert data["zone_status"] == "no_zone"
    assert data["zones"] == []


def test_school_not_found(client):
    assert client.get("/api/schools/999999").status_code == 404
    assert client.get("/api/schools/999999/zones").status_code == 404


@pytest.mark.needs_data
def test_school_zones_geojson(client, db):
    sid = school_id(db, "Hamilton Boys' High School")
    data = client.get(f"/api/schools/{sid}/zones").json()
    assert data["type"] == "FeatureCollection"
    geometry = data["features"][0]["geometry"]
    assert geometry["type"] == "MultiPolygon"
    lng, lat = geometry["coordinates"][0][0][0]  # first point of the first ring
    assert 174 < lng < 177 and -39 < lat < -37  # WGS84 near Hamilton, lng first


@pytest.mark.needs_data
def test_schools_have_a_short_years_label(client):
    data = client.get("/api/schools", params={"bbox": HAMILTON_BBOX}).json()
    by_name = {f["properties"]["name"]: f["properties"] for f in data["features"]}
    assert by_name["Hamilton Boys' High School"]["years"] == "Y9–13"  # MoE says 9-15
    assert all(p["years"] is None or p["years"].startswith("Y") for p in by_name.values())


def test_short_years():
    assert short_years("Full Primary") == "Y1–8"
    assert short_years("Secondary (Year 9-15)") == "Y9–13"
    assert short_years("Specialist School") is None


@pytest.mark.needs_data
def test_map_label_uses_the_years_really_taught(client):
    # Berkley Normal Middle (Hamilton) is "Year 7-10" by type but teaches Years 7–8
    data = client.get("/api/schools", params={"bbox": HAMILTON_BBOX}).json()
    by_name = {f["properties"]["name"]: f["properties"] for f in data["features"]}
    berkley = by_name["Berkley Normal Middle School"]
    assert berkley["years"] == "Y7–8"
    assert "year_from" not in berkley  # internal only


def test_api_answers_are_cached_for_an_hour_by_default(client, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "cache_max_age", 3600)
    response = client.get("/api/schools", params={"bbox": HAMILTON_BBOX})
    assert response.headers["Cache-Control"] == "public, max-age=3600"


def test_no_cache_while_developing(client, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "cache_max_age", 0)
    response = client.get("/api/schools", params={"bbox": HAMILTON_BBOX})
    assert response.headers["Cache-Control"] == "no-store"
