"""/api/areas: suburb outlines with rent, and the suburb panel."""

from datetime import date

import pytest

from tests.conftest import HAMILTON_BBOX


def months_between(newer: str, older: str) -> int:
    a, b = date.fromisoformat(newer), date.fromisoformat(older)
    return (a.year - b.year) * 12 + a.month - b.month


def areas(client, **params) -> list[dict]:
    data = client.get("/api/areas", params={"bbox": HAMILTON_BBOX, **params}).json()
    return [f["properties"] for f in data["features"]]


@pytest.mark.needs_data
def test_areas_in_hamilton_with_headline_rent(client):
    response = client.get("/api/areas", params={"bbox": HAMILTON_BBOX})
    assert response.status_code == 200
    data = response.json()
    assert data["type"] == "FeatureCollection"
    assert data["quarter"]  # latest quarter in the database
    assert len(data["features"]) > 20
    assert data["features"][0]["geometry"]["type"] == "MultiPolygon"

    props = [f["properties"] for f in data["features"]]
    assert all(p["bedrooms"] == "3" for p in props)  # the default
    with_rent = [p["headline_rent"] for p in props if p["headline_rent"]]
    assert len(with_rent) > 20
    for rent in with_rent:
        assert rent["median"] is not None  # no empty headline
        assert 0 <= months_between(data["quarter"], rent["quarter"]) < 12


@pytest.mark.needs_data
def test_headline_rent_uses_the_last_12_months(client):
    """Many suburbs have no 3-bedroom median in the latest quarter: an older
    one from the last 12 months fills the gap (Hamilton Central, July 2026)."""
    data = client.get("/api/areas", params={"bbox": HAMILTON_BBOX}).json()
    older = [
        f["properties"]["headline_rent"]["quarter"]
        for f in data["features"]
        if f["properties"]["headline_rent"]
        and f["properties"]["headline_rent"]["quarter"] != data["quarter"]
    ]
    assert older  # at least one headline comes from an earlier quarter


@pytest.mark.needs_data
def test_bedrooms_change_the_rent(client):
    def medians(bedrooms):
        return [
            p["headline_rent"]["median"]
            for p in areas(client, bedrooms=bedrooms)
            if p["headline_rent"]
        ]

    two, four = medians("2"), medians("4")
    assert sum(four) / len(four) > sum(two) / len(two)  # 4 bedrooms cost more on average


def test_bad_bedrooms_is_rejected(client):
    assert (
        client.get("/api/areas", params={"bbox": HAMILTON_BBOX, "bedrooms": "9"}).status_code == 422
    )


def test_small_sample_flag(client):
    for p in areas(client, bedrooms="1"):
        rent = p["headline_rent"]
        if rent and rent["bond_count"] is not None:
            assert rent["small_sample"] == (rent["bond_count"] < 10)


@pytest.mark.needs_data
def test_areas_are_suburbs_with_town_city(client):
    data = client.get("/api/areas", params={"bbox": HAMILTON_BBOX}).json()
    props = {f["properties"]["name"]: f["properties"] for f in data["features"]}
    assert props["Chartwell"]["town_city"] == "Hamilton City"
    assert props["Chartwell"]["sa2_code"].isdigit()  # where the rent comes from
    # Clean names (no "(Hamilton City)") and no water areas
    assert not any(name.endswith(")") for name in props)
    assert not any(name.startswith(("Inland water", "Inlet", "Oceanic")) for name in props)


@pytest.mark.needs_data
def test_areas_have_a_point_inside(client, db):
    """The map puts the rent dot here, so it must be inside the suburb."""
    data = client.get("/api/areas", params={"bbox": HAMILTON_BBOX}).json()
    props = data["features"][0]["properties"]
    inside = db.execute(
        """SELECT ST_Intersects(geom, ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), 4326), 2193))
           FROM area_boundaries WHERE id = %s""",
        (props["lng"], props["lat"], props["id"]),
    ).fetchone()[0]
    assert inside


# --------------------------------------------------------------------------- /api/areas/{id}
def suburb_id(client, name: str) -> int:
    return next(p["id"] for p in areas(client) if p["name"] == name)


@pytest.mark.needs_data
def test_suburb_rent_table(client):
    response = client.get(f"/api/areas/{suburb_id(client, 'Chartwell')}")
    assert response.status_code == 200
    data = response.json()

    assert data["suburb"]["name"] == "Chartwell"
    assert data["suburb"]["town_city"] == "Hamilton City"
    assert "MBIE" in data["source"]["publisher"] or "Business" in data["source"]["publisher"]
    assert data["source"]["note"]

    rows = data["rows"]
    assert rows
    assert all(r["median"] is not None for r in rows)  # empty rows are left out
    keys = [(r["dwelling_type"], r["bedrooms"]) for r in rows]
    assert len(keys) == len(set(keys))  # one row per dwelling type + bedrooms
    assert ("all", "3") in keys


@pytest.mark.needs_data
def test_suburb_rent_rows_are_in_display_order(client):
    rows = client.get(f"/api/areas/{suburb_id(client, 'Chartwell')}").json()["rows"]
    dwelling_order = ["all", "house", "apartment", "flat", "room", "boarding_house"]
    bedrooms_order = ["1", "2", "3", "4", "5+", "all"]
    positions = [
        (dwelling_order.index(r["dwelling_type"]), bedrooms_order.index(r["bedrooms"]))
        for r in rows
    ]
    assert positions == sorted(positions)


@pytest.mark.needs_data
def test_suburb_rent_rows_are_recent(client):
    latest = client.get("/api/areas", params={"bbox": HAMILTON_BBOX}).json()["quarter"]
    rows = client.get(f"/api/areas/{suburb_id(client, 'Hamilton Central')}").json()["rows"]
    assert rows
    assert all(0 <= months_between(latest, r["quarter"]) < 12 for r in rows)


def test_suburb_rent_not_found(client):
    assert client.get("/api/areas/999999999").status_code == 404


@pytest.mark.needs_data
def test_city_is_not_a_suburb(client, db):
    city_id = db.execute(
        "SELECT id FROM area_boundaries WHERE level = 'district' AND name = 'Hamilton City'"
    ).fetchone()[0]
    assert client.get(f"/api/areas/{city_id}").status_code == 404


@pytest.mark.needs_data
def test_suburb_profile(client):
    """Who lives in the suburb: census facts as percents, income ranked among suburbs."""
    p = client.get(f"/api/areas/{suburb_id(client, 'Chartwell')}").json()["profile"]
    assert p["census_year"] == 2023
    assert p["residents"] > 1000
    assert 40_000 < p["median_household_income"] < 200_000
    assert 0 <= p["household_income_higher_than_percent"] <= 100
    ages = p["age_groups"]
    assert [a["label"] for a in ages] == ["Under 15", "15–29", "30–64", "65+"]
    assert 98 <= sum(a["percent"] for a in ages) <= 102  # rounding
    for key in (
        "degree_percent",
        "owned_percent",
        "born_overseas_percent",
        "recent_arrivals_percent",
        "crowded_percent",
    ):
        assert 0 <= p[key] <= 100, key
    assert p["recent_arrivals_percent"] <= p["born_overseas_percent"]
    groups = [e["group"] for e in p["ethnicity"]]
    assert groups[0] == "european"  # the Ministry's order, not by size
    assert sum(e["percent"] for e in p["ethnicity"]) >= 100  # total responses
