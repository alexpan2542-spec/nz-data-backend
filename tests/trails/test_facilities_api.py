"""GET /api/trails/facilities: OSM toilets, parking... and peaks in a bbox."""

import pytest

# Around Whakapapa Village (Tongariro): toilets, viewpoints, peaks
WHAKAPAPA = "175.50,-39.25,175.62,-39.18"


@pytest.mark.needs_data
def test_facilities_in_bbox(client):
    response = client.get("/api/trails/facilities", params={"bbox": WHAKAPAPA})
    assert response.status_code == 200
    facilities = response.json()
    assert facilities
    types = {f["type"] for f in facilities}
    assert {"toilet", "viewpoint", "peak"} <= types
    for f in facilities:
        assert set(f) == {"id", "type", "name", "elevation", "lat", "lng"}
        assert 175.50 <= f["lng"] <= 175.62 and -39.25 <= f["lat"] <= -39.18
    # named ones first
    named = [f["name"] is not None for f in facilities]
    assert named == sorted(named, reverse=True)


@pytest.mark.needs_data
def test_facilities_by_type(client):
    response = client.get(
        "/api/trails/facilities", params={"bbox": WHAKAPAPA, "types": ["toilet", "peak"]}
    )
    assert response.status_code == 200
    assert {f["type"] for f in response.json()} == {"toilet", "peak"}


@pytest.mark.needs_data
def test_facilities_limit(client):
    # all of NZ: far more than the limit
    response = client.get("/api/trails/facilities", params={"bbox": "166,-47.5,179,-34"})
    assert response.status_code == 200
    assert len(response.json()) == 1000


def test_facilities_empty_sea(client):
    response = client.get("/api/trails/facilities", params={"bbox": "160,-45,161,-44"})
    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.parametrize(
    "params",
    [
        {},  # bbox is required
        {"bbox": "1,2,3"},
        {"bbox": "175.6,-39.2,175.5,-39.1"},  # min > max
        {"bbox": WHAKAPAPA, "types": "hut"},  # huts are items, not facilities
    ],
)
def test_facilities_bad_input(client, params):
    assert client.get("/api/trails/facilities", params=params).status_code == 422
