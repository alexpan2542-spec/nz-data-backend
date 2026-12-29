"""SQL for user accounts and sessions."""

from datetime import datetime

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.auth.google import GoogleIdentity

USER_COLUMNS = "u.id, u.email, u.name, u.picture_url"


def save_user(db: Session, who: GoogleIdentity) -> int:
    """Creates the user on their first sign-in; later sign-ins update their name,
    email and photo (they may have changed them at Google). Returns the user id."""
    sql = """
        INSERT INTO user_accounts (google_sub, email, name, picture_url)
        VALUES (:sub, :email, :name, :picture_url)
        ON CONFLICT (google_sub) DO UPDATE
           SET email = EXCLUDED.email, name = EXCLUDED.name,
               picture_url = EXCLUDED.picture_url, last_login_at = now()
        RETURNING id
    """
    params = {
        "sub": who.sub,
        "email": who.email,
        "name": who.name,
        "picture_url": who.picture_url,
    }
    return db.execute(text(sql), params).scalar_one()


def create_session(
    db: Session, user_id: int, app: str, token_hash: bytes, expires_at: datetime
) -> None:
    # Housekeeping: expired sessions are useless, so remove them now and then
    db.execute(text("DELETE FROM user_sessions WHERE expires_at < now()"))
    sql = """
        INSERT INTO user_sessions (token_hash, user_id, app, expires_at)
        VALUES (:token_hash, :user_id, :app, :expires_at)
    """
    params = {"token_hash": token_hash, "user_id": user_id, "app": app, "expires_at": expires_at}
    db.execute(text(sql), params)


def user_by_session(db: Session, token_hash: bytes) -> RowMapping | None:
    """The signed-in user, or None if the session is unknown or expired."""
    sql = f"""
        SELECT {USER_COLUMNS}
        FROM user_sessions s JOIN user_accounts u ON u.id = s.user_id
        WHERE s.token_hash = :token_hash AND s.expires_at > now()
    """
    return db.execute(text(sql), {"token_hash": token_hash}).mappings().first()


def user_by_id(db: Session, user_id: int) -> RowMapping:
    sql = f"SELECT {USER_COLUMNS} FROM user_accounts u WHERE u.id = :id"
    return db.execute(text(sql), {"id": user_id}).mappings().one()


def delete_session(db: Session, token_hash: bytes) -> None:
    db.execute(text("DELETE FROM user_sessions WHERE token_hash = :h"), {"h": token_hash})


def delete_user(db: Session, user_id: int) -> None:
    """Deletes the account; its sessions go with it (ON DELETE CASCADE)."""
    db.execute(text("DELETE FROM user_accounts WHERE id = :id"), {"id": user_id})
