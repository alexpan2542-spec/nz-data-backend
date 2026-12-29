"""SQL for the user_item_marks table (migration 016)."""

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

# The user's marks joined to the items as they are now: a mark on an item that is
# gone (DOC removed it) finds no row and is left out.
MY_MARKS = """
    SELECT m.item_type AS type, m.item_key AS key, m.mark, m.created_at,
           COALESCE(t.id, h.id, c.id) AS id, COALESCE(t.name, h.name, c.name) AS name
    FROM user_item_marks m
    LEFT JOIN trail_tracks t
           ON m.item_type = 'track' AND trail_doc_link_id(t.source_page_url) = m.item_key
    LEFT JOIN trail_huts h
           ON m.item_type = 'hut' AND h.asset_id::text = m.item_key
    LEFT JOIN trail_campsites c
           ON m.item_type = 'campsite' AND c.asset_id::text = m.item_key
    WHERE m.user_id = :user_id AND COALESCE(t.id, h.id, c.id) IS NOT NULL
"""


def like_counts(db: Session, items: list[tuple[str, str]]) -> dict[tuple[str, str], int]:
    """(type, key) -> number of likes, for the items that have any. One query for
    the whole page of cards (the index on (item_type, item_key, mark) is used)."""
    if not items:
        return {}
    rows = db.execute(
        text("""
            SELECT m.item_type, m.item_key, count(*) AS likes
            FROM user_item_marks m
            JOIN unnest(CAST(:types AS text[]), CAST(:keys AS text[])) AS i(type, key)
              ON m.item_type = i.type AND m.item_key = i.key
            WHERE m.mark = 'like'
            GROUP BY m.item_type, m.item_key
        """),
        {"types": [t for t, _ in items], "keys": [k for _, k in items]},
    )
    return {(t, k): n for t, k, n in rows}


def my_marks(db: Session, user_id: int) -> list[RowMapping]:
    """Newest first."""
    sql = MY_MARKS + " ORDER BY m.created_at DESC, m.item_type, m.item_key, m.mark"
    return list(db.execute(text(sql), {"user_id": user_id}).mappings())


def my_mark(db: Session, user_id: int, item_type: str, key: str, mark: str) -> RowMapping:
    sql = MY_MARKS + " AND m.item_type = :type AND m.item_key = :key AND m.mark = :mark"
    params = {"user_id": user_id, "type": item_type, "key": key, "mark": mark}
    return db.execute(text(sql), params).mappings().one()


def add_mark(db: Session, user_id: int, item_type: str, key: str, mark: str) -> None:
    """Idempotent: a mark that is already there is kept as it was (with its
    first created_at)."""
    db.execute(
        text("""
            INSERT INTO user_item_marks (user_id, item_type, item_key, mark)
            VALUES (:user_id, :type, :key, :mark)
            ON CONFLICT DO NOTHING
        """),
        {"user_id": user_id, "type": item_type, "key": key, "mark": mark},
    )


def remove_mark(db: Session, user_id: int, item_type: str, key: str, mark: str) -> None:
    """Idempotent: removing a mark that isn't there is fine."""
    db.execute(
        text("""
            DELETE FROM user_item_marks
            WHERE user_id = :user_id AND item_type = :type AND item_key = :key
              AND mark = :mark
        """),
        {"user_id": user_id, "type": item_type, "key": key, "mark": mark},
    )
