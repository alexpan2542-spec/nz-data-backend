"""Checking a Google ID token (the "passport" the browser got from Google).

The browser sends us the token after the user signs in on Google's own pop-up.
We never see a password. We only check that Google really made this token, for
one of our apps, and that it is still valid:

1. signature: made with Google's private key (checked with Google's public keys,
   which google-auth downloads from googleapis.com)
2. iss: the issuer is accounts.google.com
3. aud: the audience is one of OUR client IDs. Without this check, a token some
   other website got for its own app could be sent to us and accepted.
4. exp: not expired (Google's tokens last about 1 hour)

Only then do we trust what is inside: `sub` (the user's permanent Google id),
email, name, picture.
"""

from dataclasses import dataclass

import requests
from google.auth import exceptions as google_errors
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

from app.core.config import settings

# One HTTP session for downloading Google's public keys (reuses connections)
_transport = google_requests.Request(session=requests.Session())


class InvalidGoogleToken(Exception):
    """The token is fake, changed, expired, not for our apps, or sign-in is off."""


@dataclass(frozen=True)
class GoogleIdentity:
    sub: str  # Google's id for the account: our key for the user
    email: str
    name: str | None
    picture_url: str | None
    app: str  # which of our apps the token was made for (from its aud)


def verify_google_token(token: str) -> GoogleIdentity:
    """Checks the token (signature, iss, aud, exp) and returns who it is.
    Raises InvalidGoogleToken if any check fails."""
    app_by_client_id = {client_id: app for app, client_id in settings.google_client_ids.items()}
    if not app_by_client_id:
        raise InvalidGoogleToken("Sign-in is not set up (no GOOGLE_CLIENT_IDS)")

    try:
        claims = id_token.verify_oauth2_token(
            token,
            _transport,
            audience=list(app_by_client_id),  # always given: None would skip the check
            clock_skew_in_seconds=10,  # small clock differences between servers
        )
    except (ValueError, google_errors.GoogleAuthError) as error:
        raise InvalidGoogleToken(str(error)) from error

    # Google accounts' emails are verified, but don't take an unverified one
    if not claims.get("email") or not claims.get("email_verified"):
        raise InvalidGoogleToken("The Google account has no verified email")

    return GoogleIdentity(
        sub=claims["sub"],
        email=claims["email"],
        name=claims.get("name"),
        picture_url=claims.get("picture"),
        app=app_by_client_id[claims["aud"]],
    )
