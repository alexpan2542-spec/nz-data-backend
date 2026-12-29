"""verify_google_token with REAL signatures, but no network.

We play Google: make our own RSA key pair and certificate, sign ID tokens with
the private key, and give google-auth our certificate instead of downloading
Google's. So these tests run the real signature, issuer, audience and expiry
checks, exactly as they run on a real Google token.
"""

import base64
import json
import time
from datetime import UTC, datetime, timedelta

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from google.auth import crypt, jwt
from google.oauth2 import id_token

from app.auth.google import InvalidGoogleToken, verify_google_token
from app.core.config import settings

KEY_ID = "test-key"
KIWITRAIL_CLIENT_ID = "kiwitrail-test.apps.googleusercontent.com"
SCHOOLS_CLIENT_ID = "schools-test.apps.googleusercontent.com"


def make_key_and_certificate() -> tuple[bytes, str]:
    """A private key (to sign, like Google) and its public certificate (to check)."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "fake google")])
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    private_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    return private_pem, certificate.public_bytes(serialization.Encoding.PEM).decode()


PRIVATE_PEM, CERTIFICATE_PEM = make_key_and_certificate()
SIGNER = crypt.RSASigner.from_string(PRIVATE_PEM, KEY_ID)


@pytest.fixture(autouse=True)
def fake_google(monkeypatch):
    # Our certificate instead of Google's (same format as googleapis.com/oauth2/v1/certs)
    monkeypatch.setattr(id_token, "_fetch_certs", lambda request, url: {KEY_ID: CERTIFICATE_PEM})
    monkeypatch.setattr(
        settings,
        "google_client_ids",
        {"kiwitrail": KIWITRAIL_CLIENT_ID, "schools": SCHOOLS_CLIENT_ID},
    )


def make_token(**changes) -> str:
    now = int(time.time())
    claims = {
        "iss": "https://accounts.google.com",
        "aud": KIWITRAIL_CLIENT_ID,
        "sub": "110169484474386276334",
        "email": "walker@example.com",
        "email_verified": True,
        "name": "Test Walker",
        "picture": "https://lh3.googleusercontent.com/a/test",
        "iat": now,
        "exp": now + 3600,
    } | changes
    return jwt.encode(SIGNER, claims).decode()


def test_a_good_token_says_who_and_which_app():
    who = verify_google_token(make_token())
    assert who.sub == "110169484474386276334"
    assert who.email == "walker@example.com"
    assert who.name == "Test Walker"
    assert who.app == "kiwitrail"


def test_the_audience_tells_the_apps_apart():
    assert verify_google_token(make_token(aud=SCHOOLS_CLIENT_ID)).app == "schools"


def test_a_changed_token_is_refused():
    # Change the payload (another user's sub) but keep the old signature
    header, payload, signature = make_token().split(".")
    claims = json.loads(base64.urlsafe_b64decode(payload + "=="))
    claims["sub"] = "someone-else"
    forged = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
    with pytest.raises(InvalidGoogleToken):
        verify_google_token(f"{header}.{forged}.{signature}")


def test_a_token_signed_by_someone_else_is_refused():
    other_key, _ = make_key_and_certificate()
    claims = {"iss": "https://accounts.google.com", "aud": KIWITRAIL_CLIENT_ID, "sub": "x"}
    now = int(time.time())
    token = jwt.encode(
        crypt.RSASigner.from_string(other_key, KEY_ID), claims | {"iat": now, "exp": now + 60}
    ).decode()
    with pytest.raises(InvalidGoogleToken):
        verify_google_token(token)


@pytest.mark.parametrize(
    "changes",
    [
        {"aud": "another-website.apps.googleusercontent.com"},  # made for another app
        {"iss": "https://evil.example.com"},
        {"iat": int(time.time()) - 7200, "exp": int(time.time()) - 3600},  # expired
        {"email_verified": False},
        {"email": None},
    ],
)
def test_wrong_claims_are_refused(changes):
    with pytest.raises(InvalidGoogleToken):
        verify_google_token(make_token(**changes))


def test_not_a_token_is_refused():
    with pytest.raises(InvalidGoogleToken):
        verify_google_token("this-is-not-a-jwt-at-all")


def test_no_client_ids_means_sign_in_is_off(monkeypatch):
    monkeypatch.setattr(settings, "google_client_ids", {})
    with pytest.raises(InvalidGoogleToken):
        verify_google_token(make_token())
