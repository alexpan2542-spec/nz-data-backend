"""KiwiTrail search (step 11): GET /api/trails/search and GET /api/trails/items.

Real examples, so a change in ranking shows up here. HAMILTON is the map centre
(lat, lng) the frontend would send while the map shows Hamilton.
"""

import pytest

SEARCH = "/api/trails/search"
ITEMS = "/api/trails/items"
MARKERS = "/api/trails/markers"
HAMILTON = {"lat": -37.787, "lng": 175.279}
WHAKAPAPA = {"lat": -39.13, "lng": 175.64}  # near the Tongariro Alpine Crossing


def search(client, q: str, **params) -> list[dict]:
    response = client.get(SEARCH, params={"q": q, **params})
    assert response.status_code == 200, response.text
    return response.json()


def names(results: list[dict]) -> list[str]:
    return [r["name"] for r in results]


# ---------- the name rule (migration 008) ----------


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Taupō", "taupo"),  # macrons go
        ("Aoraki/Mt Cook", "aoraki mount cook"),  # signs -> space, Mt -> mount
        ("Roy's Peak", "roys peak"),  # apostrophes go (no space)
        ("Pt  Chevalier", "point chevalier"),  # Pt -> point, one space
        ("Mountain View", "mountain view"),  # only the whole word "mt"
    ],
)
def test_normalize_name(db, name, expected):
    assert db.execute("SELECT trail_normalize_name(%s)", (name,)).fetchone()[0] == expected


# ---------- /search ----------


@pytest.mark.needs_data
def test_macrons_and_case_dont_matter(client):
    results = search(client, "TAUPO", **HAMILTON)
    assert results[0]["name"] == "Taupō"
    assert results[0]["label"] == "Town"


@pytest.mark.needs_data
def test_important_places_come_first(client):
    # The city, not one of the many "Hamilton ..." streams and roads
    first = search(client, "hamilton", **HAMILTON)[0]
    assert (first["name"], first["type"], first["kind"]) == ("Hamilton", "city", "place")


@pytest.mark.needs_data
def test_a_word_inside_the_name_counts(client):
    # "Mount" is the second word of "Aoraki/Mount Cook", and "Mt" = "Mount"
    assert search(client, "mt cook", **HAMILTON)[0]["name"] == "Aoraki/Mount Cook"


@pytest.mark.needs_data
def test_tracks_huts_and_places_in_one_list(client):
    results = search(client, "tongariro", limit=10)
    kinds = {(r["kind"], r["type"]) for r in results}
    assert ("place", "national_park") in kinds
    assert ("item", "track") in kinds
    assert "Tongariro Alpine Crossing" in names(results)


@pytest.mark.needs_data
def test_shorter_name_first_when_equal(client):
    # The whole track before its sections
    assert search(client, "kepler", **HAMILTON)[0]["name"] == "Kepler Track"


@pytest.mark.needs_data
def test_typos_still_find_it(client):
    assert search(client, "tongariro crosing")[0]["name"] == "Tongariro Alpine Crossing"


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        # One wrong vowel in a short name: only 0.5 / 0.45 as trigrams, so these
        # need the edit distance (migration 009)
        ("rutorua", "Rotorua"),
        ("rotarua", "Rotorua"),  # not "Otarua Stream": also 1 edit, less important
        ("queenstwn", "Queenstown"),
        ("wellingtn", "Wellington Region"),  # same first result as "wellington"
    ],
)
@pytest.mark.needs_data
def test_one_wrong_letter_finds_the_place(client, typed, expected):
    first = search(client, typed, **HAMILTON)[0]
    assert first["name"] == expected


def test_typo_search_does_not_find_nonsense(client):
    assert search(client, "zzqqxxjj") == []


@pytest.mark.needs_data
def test_same_names_are_told_apart_by_context(client):
    mill_creeks = [r for r in search(client, "mill creek", limit=20) if r["name"] == "Mill Creek"]
    contexts = {r["context"] for r in mill_creeks}
    assert len(mill_creeks) >= 5 and len(contexts) >= 4


@pytest.mark.needs_data
def test_nearer_first_among_equals(client):
    # The same streams, seen from Hamilton and from Nelson
    from_hamilton = search(client, "mill creek", limit=20, **HAMILTON)
    from_nelson = search(client, "mill creek", limit=20, lat=-41.27, lng=173.28)
    streams_h = [r["context"] for r in from_hamilton if r["type"] == "stream"]
    streams_n = [r["context"] for r in from_nelson if r["type"] == "stream"]
    assert streams_h[0] == "Waikato"
    assert streams_n[0] in {"Nelson", "Tasman"}


@pytest.mark.needs_data
def test_result_shape(client):
    results = search(client, "hooker valley")
    track = next(r for r in results if r["type"] == "track")
    assert track["kind"] == "item" and track["label"] == "Track"
    assert 165 < track["lng"] < 179 and -48 < track["lat"] < -34
    w, s, e, n = track["bbox"]  # a track has a box, so the map can fit it
    assert w <= track["lng"] <= e and s <= track["lat"] <= n
    # the id opens the track in the track endpoint
    detail = client.get(f"/api/trails/tracks/{track['id']}").json()
    assert detail["name"] == track["name"]


@pytest.mark.needs_data
def test_areas_have_a_bbox_and_points_dont(client):
    results = {r["type"]: r for r in search(client, "waikato", limit=20)}
    assert results["region"]["bbox"] is not None
    assert all(r["bbox"] is None for r in search(client, "pinnacles hut") if r["type"] == "hut")


@pytest.mark.needs_data
def test_limit(client):
    assert len(search(client, "ta", limit=3)) == 3
    assert len(search(client, "ta")) == 8  # the default


def test_no_match_is_an_empty_list(client):
    assert search(client, "zzzzqqqq") == []


def test_signs_only_is_an_empty_list(client):
    # nothing left after cleaning, also for the typo search (3+ characters)
    assert search(client, "!!") == []
    assert search(client, "!?!") == []


@pytest.mark.parametrize(
    "params",
    [
        {"q": "t"},  # too short
        {"q": "taupo", "lat": -37.8},  # lat without lng
        {"q": "taupo", "limit": 0},
        {"q": "taupo", "limit": 21},
    ],
)
def test_search_rejects_bad_input(client, params):
    assert client.get(SEARCH, params=params).status_code == 422


# ---------- /items ----------

# Filter values the API must refuse (422), on /items and /markers
BAD_FILTERS = [
    {"bbox": "175.5,-39.3,175.8,-39.0", "grade": "Hard"},
    {"bbox": "175.5,-39.3,175.8,-39.0", "campsite_category": "Glamping"},
    {"bbox": "175.5,-39.3,175.8,-39.0", "time_min_minutes": 180, "time_max_minutes": 60},
    {"bbox": "175.5,-39.3,175.8,-39.0", "length_min_km": 5, "length_max_km": 5},
    {"bbox": "175.5,-39.3,175.8,-39.0", "length_max_km": -1},
    {"bbox": "175.5,-39.3,175.8,-39.0", "hut_bookable": "maybe"},
]


def db_order(db, point: dict, items: list[tuple[str, int]]) -> list[tuple[str, int]]:
    """These items, nearest to the point first (a track: its nearest point), as the
    database measures it: what the list's order must be."""
    rows = db.execute(
        """SELECT s.type, s.ref_id
           FROM trail_search_index s
           LEFT JOIN trail_tracks t ON s.type = 'track' AND t.id = s.ref_id
           WHERE s.kind = 'item' AND (s.type, s.ref_id) IN (
               SELECT * FROM unnest(%(types)s::text[], %(ids)s::int[]))
           ORDER BY ST_Distance(COALESCE(t.geom, s.point)::geography,
                                ST_SetSRID(ST_MakePoint(%(lng)s, %(lat)s), 4326)::geography),
                    s.name, s.type, s.ref_id""",
        {**point, "types": [t for t, _ in items], "ids": [i for _, i in items]},
    ).fetchall()
    return [(r[0], r[1]) for r in rows]


def get_items(client, **params) -> dict:
    response = client.get(ITEMS, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def has_photo(item: dict) -> bool:
    url = item["thumbnail_url"]
    return url is not None and "/no-photo/" not in url


def photos_first(items: list[dict]) -> tuple[list[dict], list[dict]]:
    """Split the list into its two groups, and check that every item with a card
    photo comes before every item without one."""
    flags = [has_photo(i) for i in items]
    assert flags == sorted(flags, reverse=True), "an item without a photo came first"
    return [i for i in items if has_photo(i)], [i for i in items if not has_photo(i)]


@pytest.mark.needs_data
def test_items_in_a_circle_nearest_first(client, db):
    page = get_items(client, radius_km=10, **WHAKAPAPA)
    assert page["total"] >= 10
    assert "Tongariro Alpine Crossing" in [i["name"] for i in page["items"]]
    # the distance only sorts: it is not sent
    assert all("distance_m" not in i for i in page["items"])
    # photos first; inside each group, nearest first (the database's distances)
    for group in photos_first(page["items"]):
        expected = db_order(db, WHAKAPAPA, [(i["type"], i["id"]) for i in group])
        assert [(i["type"], i["id"]) for i in group] == expected


@pytest.mark.needs_data
def test_items_in_a_bbox(client):
    bbox = "175.5,-39.3,175.8,-39.0"
    page = get_items(client, bbox=bbox)
    assert page["total"] > 0
    # photos first; inside each group, by name when there is no point
    for group in photos_first(page["items"]):
        item_names = [i["name"] for i in group]
        assert item_names == sorted(item_names)


@pytest.mark.needs_data
def test_items_without_a_photo_come_last(client):
    # All of NZ has both kinds (631 items have no card photo)
    nz = "166,-47.5,179,-34"
    total = get_items(client, bbox=nz, page_size=1)["total"]
    last_page = get_items(client, bbox=nz, page_size=100, page=(total + 99) // 100)
    first_page = get_items(client, bbox=nz, page_size=100)
    assert all(has_photo(i) for i in first_page["items"])
    assert not has_photo(last_page["items"][-1])


@pytest.mark.needs_data
def test_a_track_counts_when_its_line_is_in_the_area(client, db):
    # A small box on the Crossing's line, away from its marker point
    lng, lat = db.execute(
        """SELECT ST_X(p), ST_Y(p) FROM trail_tracks t,
                  LATERAL (SELECT ST_StartPoint(ST_GeometryN(geom, 1)) AS p) s
           WHERE t.id = 828"""
    ).fetchone()
    bbox = f"{lng - 0.001},{lat - 0.001},{lng + 0.001},{lat + 0.001}"
    page = get_items(client, bbox=bbox, types="track")
    assert 828 in [i["id"] for i in page["items"]]


@pytest.mark.needs_data
def test_items_filter_by_type(client):
    page = get_items(client, radius_km=20, types=["hut", "campsite"], **WHAKAPAPA)
    assert page["total"] > 0
    assert {i["type"] for i in page["items"]} <= {"hut", "campsite"}
    assert all(i["difficulty"] is None for i in page["items"])  # tracks only


@pytest.mark.needs_data
def test_pages_split_the_list_without_gaps(client):
    one = get_items(client, radius_km=20, page_size=5, **WHAKAPAPA)
    two = get_items(client, radius_km=20, page_size=5, page=2, **WHAKAPAPA)
    everything = get_items(client, radius_km=20, page_size=10, **WHAKAPAPA)
    assert one["total"] == two["total"] == everything["total"] > 10
    assert one["page"] == 1 and two["page"] == 2 and one["page_size"] == 5
    key = [(i["type"], i["id"]) for i in one["items"] + two["items"]]
    assert key == [(i["type"], i["id"]) for i in everything["items"]]


@pytest.mark.needs_data
def test_a_page_after_the_end_is_empty_but_keeps_the_total(client):
    page = get_items(client, radius_km=5, page=999, **WHAKAPAPA)
    assert page["items"] == [] and page["total"] > 0


@pytest.mark.parametrize(
    "params",
    [
        {},  # no area
        {"bbox": "175.5,-39.3,175.8,-39.0", "radius_km": 5, **WHAKAPAPA},  # two areas
        {"radius_km": 5},  # a circle needs a centre
        {"radius_km": 101, **WHAKAPAPA},
        {"bbox": "1,2,3"},
        {"bbox": "175.8,-39.3,175.5,-39.0"},  # min > max
        {"bbox": "175.5,-39.3,175.8,-39.0", "types": "boat"},
        {"bbox": "175.5,-39.3,175.8,-39.0", "page": 0},
        {"bbox": "175.5,-39.3,175.8,-39.0", "page_size": 101},
        *BAD_FILTERS,
    ],
)
def test_items_rejects_bad_input(client, params):
    assert client.get(ITEMS, params=params).status_code == 422


# ---------- /markers ----------


def get_markers(client, **params) -> list[dict]:
    response = client.get(MARKERS, params=params)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize(
    "params",
    [
        {"bbox": "175.5,-39.3,175.8,-39.0"},  # Tongariro
        {"bbox": "175.5,-39.3,175.8,-39.0", "types": ["hut", "campsite"]},
        {"bbox": "166.0,-47.5,179.0,-34.0"},  # all NZ: more than one /items page
        # with filters on, the map and the list still agree
        {
            "bbox": "166.0,-47.5,179.0,-34.0",
            "grade": ["Easy", "Expert"],
            "time_min_minutes": 60,
            "time_max_minutes": 180,
            "length_max_km": 10,
        },
        {
            "bbox": "166.0,-47.5,179.0,-34.0",
            "hut_bookable": "true",
            "campsite_category": ["Great Walk", "Basic"],
        },
    ],
)
@pytest.mark.needs_data
def test_markers_are_exactly_the_items_of_the_list(client, params):
    # The map and the list must never disagree (the Plan My Walk bug): the same
    # area and filters give the same items, the list just pages them.
    markers = get_markers(client, **params)
    page = get_items(client, page_size=100, **params)
    assert len(markers) == page["total"] > 0
    marker_keys = {(m["type"], m["id"]) for m in markers}
    assert len(marker_keys) == len(markers)  # no item twice
    assert {(i["type"], i["id"]) for i in page["items"]} <= marker_keys


@pytest.mark.needs_data
def test_markers_have_what_a_marker_needs(client):
    markers = get_markers(client, bbox="175.5,-39.3,175.8,-39.0")
    crossing = next(m for m in markers if m["type"] == "track" and m["id"] == 828)
    assert crossing["name"] == "Tongariro Alpine Crossing"
    assert crossing["difficulty"] and crossing["lat"] and crossing["lng"]
    assert all(m["difficulty"] is None for m in markers if m["type"] != "track")
    assert "distance_m" not in crossing and "completion_time" not in crossing


@pytest.mark.parametrize(
    "params",
    [
        {},  # the bbox is required
        {"bbox": "1,2,3"},
        {"bbox": "175.8,-39.3,175.5,-39.0"},  # min > max
        {"bbox": "175.5,-39.3,175.8,-39.0", "types": "boat"},
        *BAD_FILTERS,
    ],
)
def test_markers_rejects_bad_input(client, params):
    assert client.get(MARKERS, params=params).status_code == 422


# ---------- Filters (the same on /items and /markers) ----------

ALL_NZ = "166.0,-47.5,179.0,-34.0"


def counts_by_type(client, **filters) -> dict[str, int]:
    counts = {"track": 0, "hut": 0, "campsite": 0}
    for marker in get_markers(client, bbox=ALL_NZ, **filters):
        counts[marker["type"]] += 1
    return counts


@pytest.mark.parametrize(
    "filters",
    [
        {"grade": "Easiest"},
        {"time_max_minutes": 60},
        {"time_min_minutes": 1440},
        {"length_min_km": 5, "length_max_km": 10},
    ],
)
@pytest.mark.needs_data
def test_track_filters_never_hide_huts_or_campsites(client, filters):
    everything = counts_by_type(client)
    filtered = counts_by_type(client, **filters)
    assert 0 < filtered["track"] < everything["track"]
    assert filtered["hut"] == everything["hut"]
    assert filtered["campsite"] == everything["campsite"]


@pytest.mark.needs_data
def test_hut_and_campsite_filters_only_narrow_their_own_kind(client):
    everything = counts_by_type(client)
    bookable = counts_by_type(client, hut_bookable="true")
    assert 0 < bookable["hut"] < everything["hut"]
    assert bookable["track"] == everything["track"]
    great_walk = counts_by_type(client, campsite_category="Great Walk")
    assert 0 < great_walk["campsite"] < everything["campsite"]
    assert great_walk["hut"] == everything["hut"]


@pytest.mark.needs_data
def test_grades_are_or_within_the_section(client):
    easiest = counts_by_type(client, grade="Easiest")["track"]
    expert = counts_by_type(client, grade="Expert")["track"]
    both = counts_by_type(client, grade=["Easiest", "Expert"])["track"]
    # OR: more than either alone; not more than both added up (a track can be both)
    assert max(easiest, expert) < both <= easiest + expert


@pytest.mark.needs_data
def test_a_track_with_two_grades_matches_each(client):
    # 'Advanced, Expert' tracks are found by Advanced and by Expert
    advanced = {m["id"] for m in get_markers(client, bbox=ALL_NZ, grade="Advanced")}
    expert = {m["id"] for m in get_markers(client, bbox=ALL_NZ, grade="Expert")}
    assert advanced & expert


@pytest.mark.needs_data
def test_sections_are_and_between(client):
    grade_only = counts_by_type(client, grade="Easy")["track"]
    with_time = counts_by_type(client, grade="Easy", time_max_minutes=60)["track"]
    assert 0 < with_time < grade_only


@pytest.mark.needs_data
def test_length_ranges_overlap(client):
    # Urupukapuka Island tracks: 339 m to 11.6 km (short loops + the whole island)
    # are found under 1 km, and over 10 km, as both overlap its range
    def found(**filters) -> bool:
        markers = get_markers(client, bbox=ALL_NZ, types="track", **filters)
        return any(m["name"].startswith("Urupukapuka") for m in markers)

    assert found(length_max_km=1)
    assert found(length_min_km=10)
    assert not found(length_min_km=20)


@pytest.mark.needs_data
def test_a_filter_max_is_not_included(client, db):
    # "Under 1 hr" is less than 60 min: a track of exactly 1 hr is in "1-3 hr" only
    track_id = db.execute(
        """SELECT id FROM trail_tracks
           WHERE time_min_minutes = 60 AND time_max_minutes = 60 LIMIT 1"""
    ).fetchone()[0]

    def ids(**filters) -> set[int]:
        return {m["id"] for m in get_markers(client, bbox=ALL_NZ, types="track", **filters)}

    assert track_id not in ids(time_max_minutes=60)
    assert track_id in ids(time_min_minutes=60, time_max_minutes=180)


@pytest.mark.needs_data
def test_tracks_without_a_time_show_only_when_time_is_off(client, db):
    no_time = db.execute(
        "SELECT id FROM trail_tracks WHERE time_min_minutes IS NULL LIMIT 1"
    ).fetchone()[0]
    every = {m["id"] for m in get_markers(client, bbox=ALL_NZ, types="track")}
    timed = {
        m["id"] for m in get_markers(client, bbox=ALL_NZ, types="track", time_max_minutes=99999)
    }
    assert no_time in every and no_time not in timed


@pytest.mark.needs_data
def test_filters_work_in_a_circle_too(client):
    everything = get_items(client, radius_km=20, **WHAKAPAPA)
    easy = get_items(client, radius_km=20, grade="Easy", page_size=100, **WHAKAPAPA)
    assert easy["total"] < everything["total"]
    assert all("Easy" in i["difficulty"] for i in easy["items"] if i["type"] == "track")


def test_items_and_markers_carry_the_stable_key(client, db):
    """The same key in the list, on the map and in the database (migration 015)."""
    params = {"bbox": ALL_NZ}
    items = get_items(client, **params, page_size=100)["items"]
    markers = get_markers(client, **params)
    keys = {(r[0], r[1]) for r in db.execute(
        "SELECT 'track', trail_item_key('track', source_page_url, NULL) FROM trail_tracks"
        " UNION ALL SELECT 'hut', asset_id::text FROM trail_huts"
        " UNION ALL SELECT 'campsite', asset_id::text FROM trail_campsites"
    )}  # fmt: skip
    for row in items + markers:
        assert (row["type"], row["key"]) in keys
    by_id = {(m["type"], m["id"]): m["key"] for m in markers}
    assert all(by_id[i["type"], i["id"]] == i["key"] for i in items)
