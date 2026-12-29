"""SQL for the user_comments table (migration 018)."""

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

# A comment with its author. COALESCE: a Google account may have no name.
SELECT_COMMENTS = """
    SELECT c.id, c.user_id, c.body, c.created_at, c.edited_at,
           COALESCE(NULLIF(u.name, ''), 'Walker') AS author_name,
           u.picture_url AS author_picture_url
    FROM user_comments c
    JOIN user_accounts u ON u.id = c.user_id
"""


def comments_of(
    db: Session, item_type: str, key: str, before: int | None, limit: int
) -> list[RowMapping]:
    """Newest first, up to `limit`, older than comment `before` (the page cursor)."""
    sql = (
        SELECT_COMMENTS
        + """
        WHERE c.item_type = :type AND c.item_key = :key
          AND (CAST(:before AS bigint) IS NULL OR c.id < :before)
        ORDER BY c.id DESC
        LIMIT :limit
    """
    )
    params = {"type": item_type, "key": key, "before": before, "limit": limit}
    return list(db.execute(text(sql), params).mappings())


def comment_by_id(db: Session, comment_id: int) -> RowMapping | None:
    sql = SELECT_COMMENTS + " WHERE c.id = :id"
    return db.execute(text(sql), {"id": comment_id}).mappings().first()


def recent_comments_by(db: Session, user_id: int, seconds: int) -> int:
    """How many comments the user wrote in the last `seconds` (the spam limit)."""
    sql = """
        SELECT count(*) FROM user_comments
        WHERE user_id = :user_id AND created_at > now() - make_interval(secs => :secs)
    """
    return db.execute(text(sql), {"user_id": user_id, "secs": seconds}).scalar_one()


def add_comment(db: Session, user_id: int, item_type: str, key: str, body: str) -> int:
    sql = """
        INSERT INTO user_comments (user_id, item_type, item_key, body)
        VALUES (:user_id, :type, :key, :body)
        RETURNING id
    """
    params = {"user_id": user_id, "type": item_type, "key": key, "body": body}
    return db.execute(text(sql), params).scalar_one()


def edit_comment(db: Session, comment_id: int, body: str) -> None:
    """edited_at only changes when the text really changes."""
    db.execute(
        text("""
            UPDATE user_comments SET body = :body, edited_at = now()
            WHERE id = :id AND body IS DISTINCT FROM :body
        """),
        {"id": comment_id, "body": body},
    )


def delete_comment(db: Session, comment_id: int) -> None:
    db.execute(text("DELETE FROM user_comments WHERE id = :id"), {"id": comment_id})


def comment_counts(db: Session, items: list[tuple[str, str]]) -> dict[tuple[str, str], int]:
    """(type, key) -> number of comments, for the items that have any (one query for
    a page of cards; the index on (item_type, item_key, id) is used)."""
    if not items:
        return {}
    rows = db.execute(
        text("""
            SELECT c.item_type, c.item_key, count(*)
            FROM user_comments c
            JOIN unnest(CAST(:types AS text[]), CAST(:keys AS text[])) AS i(type, key)
              ON c.item_type = i.type AND c.item_key = i.key
            GROUP BY c.item_type, c.item_key
        """),
        {"types": [t for t, _ in items], "keys": [k for _, k in items]},
    )
    return {(t, k): n for t, k, n in rows}
