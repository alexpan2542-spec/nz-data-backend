"""/api/trails/marks: "save" and "completed" (step 12b-2). Sign-in uses the fake
Google of the auth tests; users, sessions and marks are real rows in the local
database, deleted at the end (test users have a 'test-' sub)."""

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.auth import router as auth_router
from app.core.config import settings
from app.main import app
from tests.auth.test_auth_api import fake_verify

MARKS = "/api/trails/marks"
COUNTS = "/api/trails/counts"


@pytest.fixture(autouse=True)
def fake_google(monkeypatch):
    monkeypatch.setattr(auth_router, "verify_google_token", fake_verify)


@pytest.fixture(scope="module")
def conn():
    with psycopg.connect(settings.psycopg_dsn, autocommit=True) as c:
        yield c
        c.execute("DELETE FROM user_accounts WHERE google_sub LIKE 'test-marks-%'")


def signed_in(sub: str) -> TestClient:
    """A fresh browser, signed in as a test user."""
    browser = TestClient(app, base_url="https://testserver")
    r = browser.post("/api/auth/google", json={"credential": f"good:test-marks-{sub}:Walker"})
    assert r.status_code == 200, r.text
    return browser


@pytest.fixture(scope="module")
def items(conn) -> dict[str, tuple[str, int, str]]:
    """One real item of each type: type -> (key, id, name)."""
    track = conn.execute(
        "SELECT trail_doc_link_id(source_page_url), id, name FROM trail_tracks"
        " WHERE name = 'Tongariro Alpine Crossing'"
    ).fetchone()
    hut = conn.execute("SELECT asset_id::text, id, name FROM trail_huts ORDER BY id").fetchone()
    camp = conn.execute(
        "SELECT asset_id::text, id, name FROM trail_campsites ORDER BY id"
    ).fetchone()
    return {"track": track, "hut": hut, "campsite": camp}


def url(item_type: str, key: str, mark: str) -> str:
    return f"{MARKS}/{item_type}/{key}/{mark}"


@pytest.mark.needs_data
def test_signed_out_gets_401_everywhere(client, items):
    key = items["track"][0]
    browser = TestClient(app, base_url="https://testserver")
    assert browser.get(MARKS).status_code == 401
    assert browser.put(url("track", key, "save")).status_code == 401
    assert browser.delete(url("track", key, "save")).status_code == 401


@pytest.mark.needs_data
def test_save_then_list_then_unsave(conn, items):
    browser = signed_in("1")
    assert browser.get(MARKS).json() == []

    key, item_id, name = items["track"]
    r = browser.put(url("track", key, "save"))
    assert r.status_code == 200
    mark = r.json()
    assert (mark["type"], mark["key"], mark["mark"]) == ("track", key, "save")
    assert (mark["id"], mark["name"]) == (item_id, name)  # the item as it is now
    assert browser.get(MARKS).json() == [mark]

    assert browser.delete(url("track", key, "save")).status_code == 204
    assert browser.get(MARKS).json() == []


@pytest.mark.needs_data
def test_put_and_delete_are_idempotent(items):
    """A double click or a retry changes nothing: still one mark, same created_at."""
    browser = signed_in("2")
    key = items["hut"][0]
    first = browser.put(url("hut", key, "completed")).json()
    again = browser.put(url("hut", key, "completed")).json()
    assert again == first
    assert len(browser.get(MARKS).json()) == 1

    assert browser.delete(url("hut", key, "completed")).status_code == 204
    assert browser.delete(url("hut", key, "completed")).status_code == 204  # already off
    assert browser.get(MARKS).json() == []


@pytest.mark.needs_data
def test_save_and_completed_are_separate_and_every_type_works(items):
    browser = signed_in("3")
    for item_type, (key, _, _) in items.items():
        for mark in ("save", "completed"):
            assert browser.put(url(item_type, key, mark)).status_code == 200
    marks = browser.get(MARKS).json()
    assert {(m["type"], m["mark"]) for m in marks} == {
        (t, m) for t in items for m in ("save", "completed")
    }
    times = [m["created_at"] for m in marks]
    assert times == sorted(times, reverse=True)  # newest first

    browser.delete(url("hut", items["hut"][0], "save"))
    left = {(m["type"], m["mark"]) for m in browser.get(MARKS).json()}
    assert ("hut", "save") not in left and ("hut", "completed") in left


@pytest.mark.needs_data
def test_users_only_see_their_own_marks(items):
    alice, bob = signed_in("alice"), signed_in("bob")
    key = items["campsite"][0]
    alice.put(url("campsite", key, "save"))
    assert bob.get(MARKS).json() == []
    # Bob removing "his" mark doesn't touch Alice's
    assert bob.delete(url("campsite", key, "save")).status_code == 204
    assert len(alice.get(MARKS).json()) == 1


@pytest.mark.parametrize(
    ("path", "status"),
    [
        ("track/0000000000000000000000000000000f/save", 404),  # the right shape, no such track
        ("hut/999999999999/save", 404),
        ("track/123/save", 422),  # a hut-style key for a track
        ("hut/abc/save", 422),
        ("track/C6E4E39377AE4FB396AA6B82C69C4573/save", 422),  # keys are lower case
        ("peak/123/save", 422),  # not an item type
        ("hut/123/favourite", 422),  # not a mark
        (f"hut/{'1' * 40}/save", 422),  # too long
    ],
)
def test_bad_or_unknown_items_are_refused(path, status):
    browser = signed_in("4")
    assert browser.put(f"{MARKS}/{path}").status_code == status
    assert browser.get(MARKS).json() == []


def test_a_mark_on_an_item_that_is_gone_is_hidden_but_can_be_removed(conn):
    """DOC removed the item (a rebuild without it): the mark stays in the table, is
    not listed, and DELETE still clears it."""
    browser = signed_in("5")
    user_id = conn.execute(
        "SELECT id FROM user_accounts WHERE google_sub = 'test-marks-5'"
    ).fetchone()[0]
    gone = "999999999998"
    conn.execute(
        "INSERT INTO user_item_marks (user_id, item_type, item_key, mark)"
        " VALUES (%s, 'hut', %s, 'save')",
        (user_id, gone),
    )
    assert browser.get(MARKS).json() == []
    assert browser.delete(url("hut", gone, "save")).status_code == 204
    left = conn.execute(
        "SELECT count(*) FROM user_item_marks WHERE user_id = %s", (user_id,)
    ).fetchone()[0]
    assert left == 0


@pytest.mark.needs_data
def test_deleting_the_account_deletes_its_marks(conn, items):
    browser = signed_in("6")
    browser.put(url("track", items["track"][0], "completed"))
    user_id = conn.execute(
        "SELECT id FROM user_accounts WHERE google_sub = 'test-marks-6'"
    ).fetchone()[0]
    assert browser.delete("/api/auth/me").status_code == 204
    left = conn.execute(
        "SELECT count(*) FROM user_item_marks WHERE user_id = %s", (user_id,)
    ).fetchone()[0]
    assert left == 0


@pytest.mark.needs_data
def test_marks_are_never_cached(items):
    browser = signed_in("7")
    assert browser.get(MARKS).headers["cache-control"] == "no-store"
    r = browser.put(url("hut", items["hut"][0], "save"))
    assert r.headers["cache-control"] == "no-store"


# ---------- Likes and their public count (step 12b-3) ----------


def likes_of(client, *items: str) -> list[int]:
    response = client.get(COUNTS, params={"items": list(items)})
    assert response.status_code == 200, response.text
    return [c["likes"] for c in response.json()]


@pytest.mark.needs_data
def test_likes_are_counted_for_everyone(client, items):
    """Two users like a track: everyone (signed out too) sees 2. Save and completed
    are private: they are not counted."""
    key = items["track"][0]
    item = f"track:{key}"
    start = likes_of(client, item)[0]  # other tests or real users may have liked it

    alice, bob = signed_in("like-alice"), signed_in("like-bob")
    assert alice.put(url("track", key, "like")).status_code == 200
    assert bob.put(url("track", key, "like")).status_code == 200
    bob.put(url("track", key, "save"))
    bob.put(url("track", key, "completed"))
    assert likes_of(client, item) == [start + 2]

    alice.put(url("track", key, "like"))  # again: still one like from Alice
    assert likes_of(client, item) == [start + 2]

    alice.delete(url("track", key, "like"))
    assert likes_of(client, item) == [start + 1]
    bob.delete(url("track", key, "like"))
    assert likes_of(client, item) == [start]


@pytest.mark.needs_data
def test_a_like_is_one_of_my_marks(items):
    browser = signed_in("like-me")
    key = items["hut"][0]
    browser.put(url("hut", key, "like"))
    assert [(m["key"], m["mark"]) for m in browser.get(MARKS).json()] == [(key, "like")]


@pytest.mark.needs_data
def test_counts_come_in_the_order_asked_with_zeros(client, items):
    hut, camp = items["hut"][0], items["campsite"][0]
    browser = signed_in("like-order")
    browser.put(url("campsite", camp, "like"))
    asked = [f"campsite:{camp}", "hut:999999999997", f"hut:{hut}", f"campsite:{camp}"]
    response = client.get(COUNTS, params={"items": asked})
    counts = response.json()
    assert [f"{c['type']}:{c['key']}" for c in counts] == asked
    assert counts[1]["likes"] == 0  # no such hut: 0, not an error
    assert counts[0]["likes"] == counts[3]["likes"] >= 1
    browser.delete(url("campsite", camp, "like"))


@pytest.mark.parametrize(
    "items_param",
    [
        [],  # nothing asked
        ["hut"],  # no key
        ["peak:123"],  # not an item type
        ["track:123"],  # not a track key
        ["hut:abc"],
        [f"hut:{n}" for n in range(101)],  # more than a page
    ],
)
def test_counts_reject_bad_input(client, items_param):
    assert client.get(COUNTS, params={"items": items_param}).status_code == 422


@pytest.mark.needs_data
def test_counts_are_never_cached(client, items):
    response = client.get(COUNTS, params={"items": [f"hut:{items['hut'][0]}"]})
    assert response.headers["cache-control"] == "no-store"
