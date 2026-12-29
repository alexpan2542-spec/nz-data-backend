"""/api/auth: Sign in with Google, for every app on this API.

    POST   /api/auth/google   the browser sends Google's ID token -> we check it,
                              save the user, and start a session (cookie)
    GET    /api/auth/me       who is signed in (null = nobody)
    POST   /api/auth/logout   end this browser's session
    DELETE /api/auth/me       delete my account (and all its sessions)

The body must be JSON: FastAPI refuses a plain HTML form, so another website
can't post to these endpoints with a form.
"""

from fastapi import APIRouter, HTTPException, Request, Response

from app.auth import repository
from app.auth.google import InvalidGoogleToken, verify_google_token
from app.auth.schemas import GoogleSignIn, User
from app.auth.sessions import CurrentUser, OptionalUser, end_session, start_session
from app.core.db import DbSession

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/google", response_model=User)
def sign_in_with_google(
    body: GoogleSignIn, request: Request, response: Response, db: DbSession
) -> User:
    """Checks Google's ID token (signature, issuer, audience = one of our apps,
    expiry), creates or updates the user, and starts a session: the answer sets
    an httpOnly cookie, which the browser then sends with every /api request."""
    try:
        who = verify_google_token(body.credential)
    except InvalidGoogleToken:
        # No details for the caller (they don't help a real user, but help an attacker)
        raise HTTPException(401, "Google sign-in failed") from None

    user_id = repository.save_user(db, who)
    # A new session id at every sign-in, and the old one (if any) is ended
    end_session(db, request, response)
    start_session(db, response, user_id, who.app)
    db.commit()
    return User(**repository.user_by_id(db, user_id))


@router.get("/me", response_model=User | None)
def who_am_i(user: OptionalUser) -> User | None:
    """The signed-in user, or null. Null, not 401: "nobody is signed in" is a
    normal answer when the app opens, not an error."""
    return user


@router.post("/logout", status_code=204)
def sign_out(request: Request, response: Response, db: DbSession) -> None:
    """Ends this browser's session. Fine to call when not signed in."""
    end_session(db, request, response)
    db.commit()


@router.delete("/me", status_code=204)
def delete_my_account(
    user: CurrentUser, request: Request, response: Response, db: DbSession
) -> None:
    """Deletes the account and every session of it (all browsers). Google is not
    told: the user can sign in again later as a new account."""
    repository.delete_user(db, user.id)
    end_session(db, request, response)
    db.commit()
