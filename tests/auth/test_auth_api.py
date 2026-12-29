"""/api/auth endpoints. Google's check is replaced by a fake here (the real check
is tested in test_google_token.py); everything after it (users, sessions,
cookies) is real and uses the local database. Test users have a 'test-' sub
and are deleted at the end."""

import hashlib

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.auth import router as auth_router
from app.auth.google import GoogleIdentity, InvalidGoogleToken
from app.auth.sessions import COOKIE_NAME
from app.core.config import settings
from app.main import app

ME = "/api/auth/me"
GOOGLE = "/api/auth/google"
LOGOUT = "/api/auth/logout"

# The fake Google: a "token" is just "good:<sub>:<name>"
TOKEN = "good:test-walker-1:Test Walker"


def fake_verify(token: str) -> GoogleIdentity:
    if not token.startswith("good:"):
        raise InvalidGoogleToken("bad")
    _, sub, name = token.split(":")
    return GoogleIdentity(
        sub=sub, email=f"{sub}@example.com", name=name, picture_url=None, app="kiwitrail"
    )


@pytest.fixture(autouse=True)
def fake_google(monkeypatch):
    monkeypatch.setattr(auth_router, "verify_google_token", fake_verify)


@pytest.fixture(scope="module")
def conn():
    """Autocommit: test writes (e.g. expiring a session) never hold locks."""
    with psycopg.connect(settings.psycopg_dsn, autocommit=True) as c:
        yield c
        c.execute("DELETE FROM user_accounts WHERE google_sub LIKE 'test-%'")


@pytest.fixture
def browser():
    """A fresh browser (its own cookie jar) for each test. https, because the
    cookie is Secure: a browser doesn't send it back over plain http."""
    return TestClient(app, base_url="https://testserver")


def sign_in(browser, token: str = TOKEN) -> dict:
    response = browser.post(GOOGLE, json={"credential": token})
    assert response.status_code == 200, response.text
    return response.json()


def test_nobody_is_signed_in_at_first(browser):
    response = browser.get(ME)
    assert response.status_code == 200 and response.json() is None


def test_sign_in_sets_a_safe_cookie_and_me_knows_the_user(browser, conn):
    user = sign_in(browser)
    assert user["name"] == "Test Walker" and user["email"] == "test-walker-1@example.com"
    assert browser.get(ME).json() == user

    cookie = next(c for c in browser.cookies.jar if c.name == COOKIE_NAME)
    assert cookie.path == "/api" and cookie.secure
    assert cookie.has_nonstandard_attr("HttpOnly")
    assert cookie.get_nonstandard_attr("SameSite").lower() == "lax"

    # The database keeps the token's hash, never the token itself
    token_hash = hashlib.sha256(cookie.value.encode()).digest()
    row = conn.execute(
        "SELECT app FROM user_sessions WHERE token_hash = %s", (token_hash,)
    ).fetchone()
    assert row == ("kiwitrail",)


def test_signing_in_again_updates_the_same_user(browser):
    first = sign_in(browser)
    again = sign_in(TestClient(app, base_url="https://testserver"), "good:test-walker-1:New Name")
    assert again["id"] == first["id"] and again["name"] == "New Name"


def test_a_bad_google_token_is_refused(browser):
    response = browser.post(GOOGLE, json={"credential": "forged-token-xxxxxxxxxxxxxxxxx"})
    assert response.status_code == 401
    assert COOKIE_NAME not in response.headers.get("set-cookie", "")


def test_a_made_up_cookie_is_nobody(browser):
    browser.cookies.set(COOKIE_NAME, "guessed-token", domain="testserver", path="/api")
    assert browser.get(ME).json() is None


def test_sign_out_ends_the_session(browser, conn):
    sign_in(browser)
    token = browser.cookies.get(COOKIE_NAME)
    assert browser.post(LOGOUT).status_code == 204
    assert browser.get(ME).json() is None
    token_hash = hashlib.sha256(token.encode()).digest()
    assert conn.execute(
        "SELECT count(*) FROM user_sessions WHERE token_hash = %s", (token_hash,)
    ).fetchone() == (0,)


def test_an_old_cookie_stops_working_after_sign_out(browser):
    # Someone copied the cookie before the user signed out: it is useless now
    sign_in(browser)
    copied = browser.cookies.get(COOKIE_NAME)
    browser.post(LOGOUT)
    thief = TestClient(app, base_url="https://testserver")
    thief.cookies.set(COOKIE_NAME, copied, domain="testserver", path="/api")
    assert thief.get(ME).json() is None


def test_an_expired_session_is_nobody(browser, conn):
    sign_in(browser)
    token_hash = hashlib.sha256(browser.cookies.get(COOKIE_NAME).encode()).digest()
    conn.execute(
        "UPDATE user_sessions SET expires_at = now() - interval '1 minute' WHERE token_hash = %s",
        (token_hash,),
    )
    assert browser.get(ME).json() is None


def test_delete_my_account(browser, conn):
    user = sign_in(browser, "good:test-walker-2:Leaving")
    other_browser = TestClient(app, base_url="https://testserver")
    sign_in(other_browser, "good:test-walker-2:Leaving")

    assert browser.delete(ME).status_code == 204
    assert browser.get(ME).json() is None
    assert other_browser.get(ME).json() is None  # every session goes with the account
    assert conn.execute(
        "SELECT count(*) FROM user_accounts WHERE id = %s", (user["id"],)
    ).fetchone() == (0,)


def test_delete_needs_a_signed_in_user(browser):
    assert browser.delete(ME).status_code == 401


def test_auth_answers_are_never_cached(browser):
    sign_in(browser)
    assert browser.get(ME).headers["cache-control"] == "no-store"


def test_a_form_post_is_refused(browser):
    # Another website could make a hidden HTML form post here; FastAPI only
    # reads a JSON body, so a form gets 422 (part of the CSRF protection)
    response = browser.post(GOOGLE, data={"credential": TOKEN})
    assert response.status_code == 422
