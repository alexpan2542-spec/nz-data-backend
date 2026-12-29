"""/api/search-history: recent searches of NZ Schools & Suburbs. Sign-in uses the
fake Google of the auth tests; users and history rows are real rows in the local
database, deleted at the end (test users have a 'test-' sub)."""

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.auth import router as auth_router
from app.core.config import settings
from app.history.schemas import MAX_HISTORY
from app.main import app
from tests.auth.test_auth_api import fake_verify

HISTORY = "/api/search-history/schools"


@pytest.fixture(autouse=True)
def fake_google(monkeypatch):
    monkeypatch.setattr(auth_router, "verify_google_token", fake_verify)


@pytest.fixture(scope="module")
def conn():
    with psycopg.connect(settings.psycopg_dsn, autocommit=True) as c:
        yield c
        c.execute("DELETE FROM user_accounts WHERE google_sub LIKE 'test-history-%'")


def signed_in(sub: str) -> TestClient:
    """A fresh browser, signed in as a test user."""
    browser = TestClient(app, base_url="https://testserver")
    r = browser.post("/api/auth/google", json={"credential": f"good:test-history-{sub}:Parent"})
    assert r.status_code == 200, r.text
    return browser


@pytest.fixture(scope="module")
def items(conn) -> dict[str, list[tuple[int, str]]]:
    """Real items of each type: type -> [(id, name), ...]."""
    schools = conn.execute(
        "SELECT id, name FROM school_directory ORDER BY id LIMIT %s", (MAX_HISTORY + 2,)
    ).fetchall()
    suburb = conn.execute(
        "SELECT id, name FROM area_boundaries WHERE level = 'suburb' ORDER BY id LIMIT 1"
    ).fetchall()
    city = conn.execute(
        "SELECT id, name FROM area_boundaries WHERE level = 'district' ORDER BY id LIMIT 1"
    ).fetchall()
    return {"school": schools, "suburb": suburb, "city": city}


@pytest.mark.needs_data
def test_signed_out_gets_401_everywhere(conn, items):
    school_id = items["school"][0][0]
    browser = TestClient(app, base_url="https://testserver")
    assert browser.get(HISTORY).status_code == 401
    assert browser.put(f"{HISTORY}/school/{school_id}").status_code == 401
    assert browser.delete(f"{HISTORY}/school/{school_id}").status_code == 401
    assert browser.delete(HISTORY).status_code == 401


@pytest.mark.needs_data
def test_newest_first_with_the_name_from_the_database(conn, items):
    browser = signed_in("order")
    (school_id, school_name) = items["school"][0]
    (suburb_id, suburb_name) = items["suburb"][0]
    (city_id, city_name) = items["city"][0]
    for path in (f"school/{school_id}", f"suburb/{suburb_id}", f"city/{city_id}"):
        assert browser.put(f"{HISTORY}/{path}").status_code == 204

    r = browser.get(HISTORY)
    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-store"
    assert [(h["type"], h["id"], h["name"]) for h in r.json()] == [
        ("city", city_id, city_name),
        ("suburb", suburb_id, suburb_name),
        ("school", school_id, school_name),
    ]


@pytest.mark.needs_data
def test_searching_again_moves_it_to_the_top_without_a_copy(conn, items):
    browser = signed_in("again")
    first, second = items["school"][0][0], items["school"][1][0]
    browser.put(f"{HISTORY}/school/{first}")
    browser.put(f"{HISTORY}/school/{second}")
    browser.put(f"{HISTORY}/school/{first}")
    assert [h["id"] for h in browser.get(HISTORY).json()] == [first, second]


@pytest.mark.needs_data
def test_only_the_newest_are_kept(conn, items):
    browser = signed_in("max")
    ids = [school_id for school_id, _ in items["school"]]  # MAX_HISTORY + 2 schools
    for school_id in ids:
        browser.put(f"{HISTORY}/school/{school_id}")
    kept = [h["id"] for h in browser.get(HISTORY).json()]
    assert kept == list(reversed(ids))[:MAX_HISTORY]
    rows = conn.execute(
        "SELECT count(*) FROM user_search_history h JOIN user_accounts u ON u.id = h.user_id"
        " WHERE u.google_sub = 'test-history-max'"
    ).fetchone()[0]
    assert rows == MAX_HISTORY  # the older ones are deleted, not just hidden


@pytest.mark.needs_data
def test_unknown_items_and_apps_are_refused(conn, items):
    browser = signed_in("unknown")
    suburb_id = items["suburb"][0][0]
    assert browser.put(f"{HISTORY}/school/2000000000").status_code == 404
    # a suburb's id is not a district's: the level must match
    assert browser.put(f"{HISTORY}/city/{suburb_id}").status_code == 404
    assert browser.put(f"{HISTORY}/track/1").status_code == 422
    assert browser.put(f"{HISTORY}/school/0").status_code == 422
    assert browser.get("/api/search-history/kiwitrail").status_code == 422
    assert browser.get(HISTORY).json() == []


@pytest.mark.needs_data
def test_remove_one_and_clear_all(conn, items):
    browser = signed_in("remove")
    first, second = items["school"][0][0], items["school"][1][0]
    browser.put(f"{HISTORY}/school/{first}")
    browser.put(f"{HISTORY}/school/{second}")

    assert browser.delete(f"{HISTORY}/school/{first}").status_code == 204
    assert browser.delete(f"{HISTORY}/school/{first}").status_code == 204  # idempotent
    assert [h["id"] for h in browser.get(HISTORY).json()] == [second]

    assert browser.delete(HISTORY).status_code == 204
    assert browser.get(HISTORY).json() == []


@pytest.mark.needs_data
def test_each_user_sees_only_their_own(conn, items):
    alice, bob = signed_in("alice"), signed_in("bob")
    alice.put(f"{HISTORY}/school/{items['school'][0][0]}")
    assert bob.get(HISTORY).json() == []
    bob.delete(HISTORY)  # clears Bob's, not Alice's
    assert len(alice.get(HISTORY).json()) == 1


@pytest.mark.needs_data
def test_a_row_whose_id_changed_name_is_left_out(conn, items):
    """After a re-import an id can point to another item: never show it."""
    browser = signed_in("renamed")
    school_id = items["school"][0][0]
    browser.put(f"{HISTORY}/school/{school_id}")
    conn.execute(
        "UPDATE user_search_history SET name = 'An old school name'"
        " WHERE item_id = %s AND user_id ="
        " (SELECT id FROM user_accounts WHERE google_sub = 'test-history-renamed')",
        (school_id,),
    )
    assert browser.get(HISTORY).json() == []


@pytest.mark.needs_data
def test_deleting_the_account_deletes_the_history(conn, items):
    browser = signed_in("gone")
    browser.put(f"{HISTORY}/school/{items['school'][0][0]}")
    user_id = conn.execute(
        "SELECT id FROM user_accounts WHERE google_sub = 'test-history-gone'"
    ).fetchone()[0]

    def rows() -> int:
        sql = "SELECT count(*) FROM user_search_history WHERE user_id = %s"
        return conn.execute(sql, (user_id,)).fetchone()[0]

    assert rows() == 1
    assert browser.delete("/api/auth/me").status_code == 204
    assert rows() == 0
