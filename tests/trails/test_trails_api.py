"""/api/trails: KiwiTrail tracks, routes, 3D lines, regions and elevation tiles.

Track 1 is DOC's "Pudding Hill Track" (one route, 4.7 km); track 11 "Avoca Valley
Track" has two routes; track 258 is on the Chatham Islands (no elevation data).
"""

import pytest

MISSING = 999_999


@pytest.mark.needs_data
def test_track_detail(client):
    response = client.get("/api/trails/tracks/1")
    assert response.status_code == 200
    track = response.json()
    assert track["name"] == "Pudding Hill Track"
    assert track["type"] == "track"
    assert track["weather_url"].startswith("https://widgets.niwa.co.nz/")
    assert track["geom_geojson"]["type"] == "Feature"
    assert track["geom_geojson"]["geometry"]["type"] == "LineString"
    # the marker point lies in NZ, and GeoJSON is [lng, lat]
    assert 165 < track["lng"] < 179 and -48 < track["lat"] < -34
    lng, lat = track["geom_geojson"]["geometry"]["coordinates"][0]
    assert 165 < lng < 179 and -48 < lat < -34


@pytest.mark.needs_data
def test_routes_have_a_height_profile(client):
    routes = client.get("/api/trails/tracks/11/routes").json()
    assert [r["route_no"] for r in routes] == [1, 2]
    for r in routes:
        assert r["track_id"] == 11
        assert r["geojson"]["properties"] == {"id": r["id"], "track_id": 11}
        # a height every 10 m: about length / 10 + 1 points
        assert abs(len(r["elevations"]) - (r["length_m"] / 10 + 1)) <= 1
        heights = [h for h in r["elevations"] if h is not None]
        assert min(heights) == r["elev_min"] and max(heights) == r["elev_max"]


@pytest.mark.needs_data
def test_3d_lines_have_height(client):
    data = client.get("/api/trails/tracks/1/3d").json()
    assert data["type"] == "FeatureCollection"
    (feature,) = data["features"]
    assert feature["properties"]["step_m"] == 10
    coords = feature["geometry"]["coordinates"]
    assert all(len(c) == 3 for c in coords)  # lng, lat, height
    assert max(c[2] for c in coords) == feature["properties"]["elev_max"]


@pytest.mark.needs_data
def test_track_without_elevation_data(client):
    """Chatham Islands: no tiles, so routes without a profile and no 3D lines."""
    routes = client.get("/api/trails/tracks/258/routes").json()
    assert routes and all(r["length_m"] is None and r["elevations"] == [] for r in routes)
    assert client.get("/api/trails/tracks/258/3d").json()["features"] == []


@pytest.mark.parametrize("path", ["", "/routes", "/3d"])
def test_unknown_track_is_404(client, path):
    """The old API answered null / [] / an empty collection; 404 is clearer."""
    assert client.get(f"/api/trails/tracks/{MISSING}{path}").status_code == 404


@pytest.mark.needs_data
def test_regions(client):
    regions = client.get("/api/trails/regions").json()
    assert len(regions) == 17
    assert {"region_code": "03", "region_name": "Waikato Region"} in regions

    waikato = client.get("/api/trails/regions/03").json()
    assert waikato["type"] == "Feature"
    assert waikato["properties"]["region_name"] == "Waikato Region"
    assert waikato["geometry"]["type"] in ("Polygon", "MultiPolygon")


def test_unknown_region_is_404(client):
    """The old API crashed (500) on an unknown code."""
    assert client.get("/api/trails/regions/00").status_code == 404


@pytest.mark.needs_data
def test_elevation_tiles(client):
    data = client.get("/api/trails/elevation-tiles").json()
    assert data["type"] == "FeatureCollection"
    assert len(data["features"]) == 144
    assert data["features"][0]["properties"] == {"id": 1}


# ---------- The detail page: GET /api/trails/items/{type}/{id} (DOC pages, step 4) ----------


def item_id(db, table: str, name: str) -> int:
    """Look ids up by name: rebuild_all gives items new ids."""
    return db.execute(f"SELECT id FROM {table} WHERE name ILIKE %s", (name,)).fetchone()[0]


@pytest.mark.needs_data
def test_track_detail_with_its_doc_page(client, db):
    tac = item_id(db, "trail_tracks", "Tongariro Alpine Crossing")
    item = client.get(f"/api/trails/items/track/{tac}").json()
    assert (item["type"], item["id"], item["name"]) == ("track", tac, "Tongariro Alpine Crossing")
    # the stable key: the DOC link id of the walk's page
    assert len(item["key"]) == 32 and item["key"] in item["source_page_url"].lower()
    doc = item["doc"]
    assert doc["url"].startswith("https://www.doc.govt.nz/")
    assert doc["attribution"] == "Source: Department of Conservation (CC BY 4.0)"
    assert doc["copied_at"] and doc["intro"] and doc["key_facts"] and doc["sections"]
    assert {s["title"] for s in doc["sections"]} >= {"Description", "Getting there"}

    photos = doc["photos"]
    assert photos[0]["credit"] == "DOC"  # the hero comes first
    assert len(photos) >= 5  # the gallery
    assert all(p["display_url"].startswith("https://www.doc.govt.nz/thumbs/hero/") for p in photos)
    assert all(p["licence"] not in ("copyright", "unknown") for p in photos)
    assert "Janice Chen" not in {p["credit"] for p in photos}  # her photo is ©


@pytest.mark.needs_data
def test_related_items_open_our_own_items(client, db):
    """McIntosh Hut's page lists its track; the API adds our id for it."""
    hut = item_id(db, "trail_huts", "McIntosh Hut")
    related = client.get(f"/api/trails/items/hut/{hut}").json()["doc"]["related"]
    track = next(r for r in related if r["title"] == "Mt McIntosh Loop Track")
    assert track["group"] == "Tracks to this hut"
    assert track["item_type"] == "track"
    assert track["item_id"] == item_id(db, "trail_tracks", "Mt McIntosh Loop Track")


@pytest.mark.needs_data
def test_no_doc_content_when_the_page_is_about_something_else(client, db):
    """10 East Coast huts link to DOC's "Te Urewera hut removals" page: showing that
    as the hut's own page would be wrong."""
    hut = item_id(db, "trail_huts", "Te Pua Hut")
    item = client.get(f"/api/trails/items/hut/{hut}").json()
    assert item["name"] == "Te Pua Hut" and item["doc"] is None
    asset_id = db.execute("SELECT asset_id FROM trail_huts WHERE id = %s", (hut,)).fetchone()[0]
    assert item["key"] == str(asset_id)  # a hut's stable key: its DOC asset id


def test_unknown_item_or_type(client):
    assert client.get(f"/api/trails/items/hut/{MISSING}").status_code == 404
    assert client.get("/api/trails/items/boat/1").status_code == 422


def test_copyright_and_unknown_photos_are_never_sent():
    """Checked on every page that has such photos, not only on a few examples."""
    from sqlalchemy import text
    from sqlalchemy.orm import Session

    from app.core.db import engine
    from app.trails.repository import photos_we_may_show

    with Session(engine) as db:
        pages = db.execute(
            text(
                "SELECT DISTINCT link_id FROM trail_doc_photos"
                " WHERE licence IN ('copyright', 'unknown')"
            )
        ).scalars()
        for link_id in pages:
            for nc in (True, False):
                licences = {p["licence"] for p in photos_we_may_show(db, link_id, nc)}
                assert not licences & {"copyright", "unknown"}
                if not nc:
                    assert not any("-nc" in licence for licence in licences)


def test_no_derivatives_photos_must_not_be_cropped(client, db):
    row = db.execute(
        """
        SELECT x.id FROM trail_doc_photos ph
        JOIN trail_tracks x ON trail_doc_link_id(x.source_page_url) = ph.link_id
        WHERE ph.licence LIKE '%-nd-%' AND ph.licence NOT LIKE '%-nc-%'
        LIMIT 1
        """
    ).fetchone()
    if row is None:
        pytest.skip("no ND photo in the data")
    photos = client.get(f"/api/trails/items/track/{row[0]}").json()["doc"]["photos"]
    nd = [p for p in photos if "-nd-" in p["licence"]]
    assert nd and all(p["may_crop"] is False for p in nd)


@pytest.mark.parametrize(
    ("licence", "name"),
    [
        ("doc", "DOC"),
        ("cc0", "CC0"),
        ("cc-by-4.0", "CC BY 4.0"),
        ("cc-by-nc-sa-2.0", "CC BY-NC-SA 2.0"),
    ],
)
def test_licence_names(licence, name):
    from app.trails.router import licence_name

    assert licence_name(licence) == name
