"""/api/trails/comments (step 12b-4). Sign-in uses the fake Google of the auth
tests; users and comments are real rows in the local database, deleted at the end
(test users have a 'test-' sub)."""

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.auth import router as auth_router
from app.comments import router as comments_router
from app.core.config import settings
from app.main import app
from tests.auth.test_auth_api import fake_verify

COMMENTS = "/api/trails/comments"
COUNTS = "/api/trails/counts"


@pytest.fixture(autouse=True)
def fake_google(monkeypatch):
    monkeypatch.setattr(auth_router, "verify_google_token", fake_verify)


@pytest.fixture(scope="module")
def conn():
    with psycopg.connect(settings.psycopg_dsn, autocommit=True) as c:
        yield c
        c.execute("DELETE FROM user_accounts WHERE google_sub LIKE 'test-comments-%'")


def signed_in(sub: str, name: str = "Walker") -> TestClient:
    browser = TestClient(app, base_url="https://testserver")
    r = browser.post("/api/auth/google", json={"credential": f"good:test-comments-{sub}:{name}"})
    assert r.status_code == 200, r.text
    return browser


def item_url(key: str, item_type: str = "hut") -> str:
    return f"{COMMENTS}/{item_type}/{key}"


def fresh_hut(conn, n: int) -> str:
    """The n-th hut: a different item per test, so counts and pages don't mix."""
    return conn.execute(
        "SELECT asset_id::text FROM trail_huts ORDER BY id OFFSET %s LIMIT 1", (n,)
    ).fetchone()[0]


@pytest.mark.needs_data
def test_write_read_edit_delete(conn, client):
    key = fresh_hut(conn, 1)
    alice = signed_in("alice", "Alice K")

    r = alice.post(item_url(key), json={"body": "  Great views.\r\n\r\n\r\n\r\nSteep steps!  "})
    assert r.status_code == 201
    comment = r.json()
    assert comment["body"] == "Great views.\n\nSteep steps!"  # tidied
    assert comment["author"] == {"name": "Alice K", "picture_url": None}
    assert comment["mine"] is True and comment["edited_at"] is None
    assert "email" not in str(comment)

    # Everyone can read it; it isn't "mine" for them
    page = client.get(item_url(key)).json()
    assert [c["id"] for c in page["comments"]] == [comment["id"]]
    assert page["comments"][0]["mine"] is False and page["has_more"] is False

    r = alice.patch(f"{COMMENTS}/{comment['id']}", json={"body": "Great views at sunset."})
    assert r.status_code == 200
    assert r.json()["body"] == "Great views at sunset." and r.json()["edited_at"] is not None

    assert alice.delete(f"{COMMENTS}/{comment['id']}").status_code == 204
    assert client.get(item_url(key)).json()["comments"] == []
    assert alice.delete(f"{COMMENTS}/{comment['id']}").status_code == 404


@pytest.mark.needs_data
def test_saving_the_same_text_is_not_an_edit(conn):
    alice = signed_in("same")
    c = alice.post(item_url(fresh_hut(conn, 2)), json={"body": "Hello"}).json()
    again = alice.patch(f"{COMMENTS}/{c['id']}", json={"body": " Hello "}).json()
    assert again["edited_at"] is None


@pytest.mark.needs_data
def test_only_the_author_can_change_a_comment(conn):
    alice, bob = signed_in("own-alice"), signed_in("own-bob")
    c = alice.post(item_url(fresh_hut(conn, 3)), json={"body": "Mine"}).json()
    assert bob.patch(f"{COMMENTS}/{c['id']}", json={"body": "Hacked"}).status_code == 403
    assert bob.delete(f"{COMMENTS}/{c['id']}").status_code == 403
    assert alice.get(item_url(fresh_hut(conn, 3))).json()["comments"][0]["body"] == "Mine"


@pytest.mark.needs_data
def test_signed_out_can_read_but_not_write(conn, client):
    key = fresh_hut(conn, 4)
    assert client.get(item_url(key)).status_code == 200
    browser = TestClient(app, base_url="https://testserver")
    assert browser.post(item_url(key), json={"body": "Hi"}).status_code == 401
    assert browser.patch(f"{COMMENTS}/1", json={"body": "Hi"}).status_code == 401
    assert browser.delete(f"{COMMENTS}/1").status_code == 401


@pytest.mark.needs_data
def test_pages_newest_first_without_gaps(conn, client, monkeypatch):
    monkeypatch.setattr(comments_router, "RATE_LIMIT", 100)
    key = fresh_hut(conn, 5)
    alice = signed_in("pages")
    ids = [alice.post(item_url(key), json={"body": f"Comment {i}"}).json()["id"] for i in range(7)]

    first = client.get(item_url(key), params={"limit": 3}).json()
    assert [c["id"] for c in first["comments"]] == ids[::-1][:3] and first["has_more"]
    seen = [c["id"] for c in first["comments"]]
    while first["has_more"]:
        first = client.get(item_url(key), params={"limit": 3, "before": seen[-1]}).json()
        seen += [c["id"] for c in first["comments"]]
    assert seen == ids[::-1]


@pytest.mark.needs_data
def test_comment_counts_with_likes(conn, client):
    key = fresh_hut(conn, 6)
    alice, bob = signed_in("count-alice"), signed_in("count-bob")
    alice.post(item_url(key), json={"body": "One"})
    c = bob.post(item_url(key), json={"body": "Two"}).json()
    bob.put(f"/api/trails/marks/hut/{key}/like")

    counts = client.get(COUNTS, params={"items": [f"hut:{key}"]}).json()[0]
    assert (counts["comments"], counts["likes"]) == (2, 1)
    bob.delete(f"{COMMENTS}/{c['id']}")
    assert client.get(COUNTS, params={"items": [f"hut:{key}"]}).json()[0]["comments"] == 1


@pytest.mark.needs_data
def test_spam_limit(conn):
    alice = signed_in("spam")
    key = fresh_hut(conn, 7)
    for i in range(comments_router.RATE_LIMIT):
        assert alice.post(item_url(key), json={"body": f"{i}"}).status_code == 201
    assert alice.post(item_url(key), json={"body": "one too many"}).status_code == 429


@pytest.mark.parametrize(
    "body",
    [{"body": ""}, {"body": "   \n  "}, {"body": "x" * 1001}, {}, {"body": 5}],
)
@pytest.mark.needs_data
def test_bad_text_is_refused(conn, body):
    alice = signed_in("bad-text")
    assert alice.post(item_url(fresh_hut(conn, 8)), json=body).status_code == 422


@pytest.mark.needs_data
def test_1000_characters_is_fine(conn):
    alice = signed_in("long")
    r = alice.post(item_url(fresh_hut(conn, 9)), json={"body": "é" * 1000})
    assert r.status_code == 201  # characters, not bytes


@pytest.mark.parametrize(
    ("method", "path", "status"),
    [
        ("post", "hut/999999999996", 404),  # no such hut
        ("post", "track/123", 422),  # not a track key
        ("post", "peak/123", 422),
        ("get", "track/123", 422),
        ("get", "hut/999999999996", 200),  # an unknown item has no comments
    ],
)
def test_bad_or_unknown_items(method, path, status):
    alice = signed_in("items")
    kwargs = {"json": {"body": "Hi"}} if method == "post" else {}
    assert getattr(alice, method)(f"{COMMENTS}/{path}", **kwargs).status_code == status


@pytest.mark.needs_data
def test_html_is_kept_as_plain_text(conn, client):
    """Stored and returned as typed: the frontend shows it as text, so it never runs."""
    alice = signed_in("html")
    key = fresh_hut(conn, 10)
    alice.post(item_url(key), json={"body": "<script>alert(1)</script>"})
    assert client.get(item_url(key)).json()["comments"][0]["body"] == "<script>alert(1)</script>"


@pytest.mark.needs_data
def test_deleting_the_account_deletes_its_comments(conn, client):
    alice = signed_in("gone")
    key = fresh_hut(conn, 11)
    alice.post(item_url(key), json={"body": "Bye"})
    assert alice.delete("/api/auth/me").status_code == 204
    assert client.get(item_url(key)).json()["comments"] == []


@pytest.mark.needs_data
def test_comments_are_never_cached(conn, client):
    assert client.get(item_url(fresh_hut(conn, 12))).headers["cache-control"] == "no-store"
