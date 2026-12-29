"""/api/search-index: everything the search box can find."""

import pytest

from app.search.index import (
    authority_tag,
    make_subtitle,
    year_tag,
    zone_tag,
)


def group(client, group_type: str) -> list[dict]:
    groups = client.get("/api/search-index").json()["groups"]
    return next(g for g in groups if g["type"] == group_type)["items"]


@pytest.mark.needs_data
def test_search_index_has_suburb_and_school_groups(client):
    response = client.get("/api/search-index")
    assert response.status_code == 200

    groups = response.json()["groups"]
    assert [(g["type"], g["label"]) for g in groups] == [
        ("city", "Cities & districts"),
        ("suburb", "Suburbs"),
        ("school", "Schools"),
    ]
    assert 60 <= len(groups[0]["items"]) <= 70  # NZ has 67 councils
    assert len(groups[1]["items"]) > 2000  # SA2 areas without water: about 2,160
    assert len(groups[2]["items"]) > 2000  # all of NZ: about 2,560 open schools


@pytest.mark.needs_data
def test_school_items_have_name_place_and_point(client):
    items = group(client, "school")
    hamilton = [i for i in items if i["name"] == "Hamilton Boys' High School"]
    assert len(hamilton) == 1

    item = hamilton[0]
    assert set(item) == {"id", "name", "subtitle", "lat", "lng", "tags"}
    assert [t["label"] for t in item["tags"]] == ["Years 9–13", "Public", "Zoned"]
    assert item["tags"][1] == {"kind": "authority", "value": "public", "label": "Public"}
    assert "Hamilton" in item["subtitle"]
    assert 175.20 <= item["lng"] <= 175.33 and -37.83 <= item["lat"] <= -37.73

    # The id works with the school detail endpoint
    detail = client.get(f"/api/schools/{item['id']}").json()
    assert detail["name"] == "Hamilton Boys' High School"


def test_only_open_schools_are_listed(client, db):
    items = group(client, "school")
    open_count = db.execute(
        "SELECT count(*) FROM school_directory WHERE status = 'open'"
    ).fetchone()[0]
    assert len(items) == open_count


@pytest.mark.needs_data
def test_macrons_are_kept(client):
    # The frontend removes macrons for matching; the API must send the real names.
    names = {i["name"] for i in group(client, "school")}
    assert any("ā" in n or "ō" in n for n in names)


@pytest.mark.needs_data
def test_search_index_is_gzipped(client):
    response = client.get("/api/search-index", headers={"Accept-Encoding": "gzip"})
    assert response.headers.get("Content-Encoding") == "gzip"


def test_make_subtitle():
    assert make_subtitle("Frankton", "Hamilton") == "Frankton, Hamilton"
    assert make_subtitle(None, "Hamilton") == "Hamilton"
    assert make_subtitle("Taupō", "Taupō") == "Taupō"
    assert make_subtitle(None, None) == ""


@pytest.mark.parametrize(
    ("school_type", "expected"),
    [
        ("Full Primary", "Years 1–8"),
        ("Contributing", "Years 1–6"),
        ("Intermediate", "Years 7–8"),
        ("Secondary (Year 9-15)", "Years 9–13"),  # MoE's 15 is shown as 13
        ("Secondary (Year 11-15)", "Years 11–13"),
        ("Composite", "Years 1–13"),
        ("Restricted Composite (Year 7-10)", "Years 7–10"),
        ("Specialist School", "Specialist School"),  # no year levels: shown as is
    ],
)
def test_year_tag(school_type, expected):
    tag = year_tag(school_type)
    assert tag.kind == "years"
    assert tag.label == expected


def test_authority_tag():
    assert authority_tag("State").value == "public"
    assert authority_tag("State : Integrated").label == "State-integrated"
    assert authority_tag("Private : Fully Registered").value == "private"
    assert authority_tag("Charter School").value == "charter"
    assert authority_tag(None) is None


def test_zone_tag():
    assert zone_tag(True, True).value == "zoned"
    assert zone_tag(False, True).label == "Zone in writing"
    assert zone_tag(False, False).value == "no_zone"


@pytest.mark.needs_data
def test_no_zone_school_is_tagged(client):
    items = group(client, "school")
    lake = next(i for i in items if i["name"] == "Lake Rerewhakaaitu School")
    assert [t["label"] for t in lake["tags"]] == ["Years 1–8", "Public", "No zone"]


@pytest.mark.needs_data
def test_suburb_items(client):
    suburbs = group(client, "suburb")
    by_name = {}
    for s in suburbs:
        by_name.setdefault(s["name"], []).append(s)

    # Names have no "(Hamilton City)" suffix: the council is the subtitle
    assert not any(s["name"].endswith(")") for s in suburbs)
    assert by_name["Chartwell"][0]["subtitle"] == "Hamilton City"
    # The same name in two cities: the subtitle tells them apart
    assert {s["subtitle"] for s in by_name["Hillcrest East"]} >= {"Hamilton City", "Auckland"}

    item = by_name["Chartwell"][0]
    min_lng, min_lat, max_lng, max_lat = item["bbox"]
    assert min_lng < item["lng"] < max_lng and min_lat < item["lat"] < max_lat
    assert "tags" not in item or item["tags"] == []


@pytest.mark.needs_data
def test_suburb_ids_match_the_map(client):
    """The map (/api/areas) and the search use the same suburb ids,
    so the map can highlight the suburb the user picked."""
    from tests.conftest import HAMILTON_BBOX

    chartwell = next(s for s in group(client, "suburb") if s["name"] == "Chartwell")
    areas = client.get("/api/areas", params={"bbox": HAMILTON_BBOX}).json()["features"]
    on_map = next(f["properties"] for f in areas if f["properties"]["id"] == chartwell["id"])
    assert on_map["name"] == "Chartwell"


def test_water_areas_are_left_out(client):
    names = [s["name"] for s in group(client, "suburb")]
    assert not any(n.startswith(("Inland water", "Inlet", "Oceanic")) for n in names)


def test_schools_have_no_bbox(client):
    assert all("bbox" not in s for s in group(client, "school"))


@pytest.mark.needs_data
def test_city_items(client):
    cities = {c["name"]: c for c in group(client, "city")}
    assert "Auckland" in cities
    assert "Ōtorohanga District" in cities  # macrons kept
    assert "Area Outside Territorial Authority" not in cities

    hamilton = cities["Hamilton City"]
    assert hamilton["subtitle"].endswith(" schools")
    assert 50 <= int(hamilton["subtitle"].split()[0]) <= 70
    min_lng, min_lat, max_lng, max_lat = hamilton["bbox"]
    # The box covers central Hamilton (Garden Place) …
    assert min_lng < 175.279 < max_lng and min_lat < -37.787 < max_lat
    # … and is city-sized, not the whole Waikato
    assert max_lng - min_lng < 0.2 and max_lat - min_lat < 0.2


@pytest.mark.needs_data
def test_city_box_is_land_only(client):
    """Council boundaries go 12 nautical miles out to sea; the box must not."""
    auckland = next(c for c in group(client, "city") if c["name"] == "Auckland")
    min_lng, min_lat, max_lng, max_lat = auckland["bbox"]
    # Land Auckland: about 174.2–175.6 E (incl. Great Barrier), -37.5 to -36.0
    assert 174.0 < min_lng and max_lng < 175.7
    assert -37.6 < min_lat and max_lat < -35.8


def test_auckland_suburbs_say_auckland(client):
    suburbs = group(client, "suburb")
    assert not any(s["subtitle"].endswith("Local Board Area") for s in suburbs)


def test_year_tag_uses_the_years_really_taught():
    # Berkley Normal Middle is "Year 7-10" by type but teaches Years 7–8
    tag = year_tag("Restricted Composite (Year 7-10)", (7, 8))
    assert tag.label == "Years 7–8"
    assert tag.value == "7-8"


@pytest.mark.needs_data
def test_search_index_shows_berkley_as_years_7_to_8(client):
    groups = client.get("/api/search-index").json()["groups"]
    schools = next(g for g in groups if g["type"] == "school")["items"]
    berkley = next(s for s in schools if s["name"] == "Berkley Normal Middle School")
    years = next(t for t in berkley["tags"] if t["kind"] == "years")
    assert years["label"] == "Years 7–8"
