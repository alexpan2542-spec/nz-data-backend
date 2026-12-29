"""SQL for the user_search_history table (migration 021)."""

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.history.schemas import MAX_HISTORY

# Each item type's name, by id, from the tables the search index is built from
# (app/search/repository.py): schools, and areas at the right level.
ITEM_NAME_SQL = {
    "school": "SELECT name FROM school_directory WHERE id = :id",
    "suburb": "SELECT name FROM area_boundaries WHERE id = :id AND level = 'suburb'",
    "city": "SELECT name FROM area_boundaries WHERE id = :id AND level = 'district'",
}


def item_name(db: Session, item_type: str, item_id: int) -> str | None:
    """The item's name now, or None if there is no such item."""
    return db.execute(text(ITEM_NAME_SQL[item_type]), {"id": item_id}).scalar()


def my_history(db: Session, user_id: int, app: str) -> list[RowMapping]:
    """Newest first. A row whose id now has another name (the data was
    re-imported and ids changed) is left out, so it can't open the wrong place."""
    return list(
        db.execute(
            text("""
                SELECT h.item_type AS type, h.item_id AS id, h.name, h.searched_at
                FROM user_search_history h
                LEFT JOIN school_directory s
                       ON h.item_type = 'school' AND s.id = h.item_id
                LEFT JOIN area_boundaries a
                       ON h.item_type IN ('suburb', 'city') AND a.id = h.item_id
                      AND a.level = CASE h.item_type WHEN 'suburb' THEN 'suburb'
                                                     ELSE 'district' END
                WHERE h.user_id = :user_id AND h.app = :app
                  AND COALESCE(s.name, a.name) = h.name
                ORDER BY h.searched_at DESC, h.item_type, h.item_id
                LIMIT :limit
            """),
            {"user_id": user_id, "app": app, "limit": MAX_HISTORY},
        ).mappings()
    )


def add_search(
    db: Session, user_id: int, app: str, item_type: str, item_id: int, name: str
) -> None:
    """Saves the search, or moves it to the top if it was already there; then
    keeps only the newest MAX_HISTORY rows of this user and app."""
    params = {"user_id": user_id, "app": app, "type": item_type, "id": item_id}
    db.execute(
        text("""
            INSERT INTO user_search_history (user_id, app, item_type, item_id, name)
            VALUES (:user_id, :app, :type, :id, :name)
            ON CONFLICT (user_id, app, item_type, item_id)
            DO UPDATE SET name = EXCLUDED.name, searched_at = now()
        """),
        {**params, "name": name},
    )
    db.execute(
        text("""
            DELETE FROM user_search_history
            WHERE user_id = :user_id AND app = :app
              AND (item_type, item_id) NOT IN (
                  SELECT item_type, item_id FROM user_search_history
                  WHERE user_id = :user_id AND app = :app
                  ORDER BY searched_at DESC, item_type, item_id
                  LIMIT :limit)
        """),
        {"user_id": user_id, "app": app, "limit": MAX_HISTORY},
    )


def remove_search(db: Session, user_id: int, app: str, item_type: str, item_id: int) -> None:
    """Idempotent: removing a search that isn't there is fine."""
    db.execute(
        text("""
            DELETE FROM user_search_history
            WHERE user_id = :user_id AND app = :app AND item_type = :type
              AND item_id = :id
        """),
        {"user_id": user_id, "app": app, "type": item_type, "id": item_id},
    )


def clear_history(db: Session, user_id: int, app: str) -> None:
    db.execute(
        text("DELETE FROM user_search_history WHERE user_id = :user_id AND app = :app"),
        {"user_id": user_id, "app": app},
    )
