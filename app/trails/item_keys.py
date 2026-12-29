"""An item's stable key (migration 015), shared by the user features (marks,
comments): check its shape, and find the item it belongs to."""

import re

from fastapi import HTTPException
from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

# The shape of each type's key: a DOC link id or a DOC asset id
KEY_PATTERN = {
    "track": re.compile(r"[0-9a-f]{32}"),
    "hut": re.compile(r"[0-9]{1,18}"),
    "campsite": re.compile(r"[0-9]{1,18}"),
}

# The item with this stable key, per type. Each lookup uses the unique index from
# migration 015. item_type always comes from a Literal or KEY_PATTERN, never free text.
ITEM_BY_KEY = {
    "track": "SELECT id, name FROM trail_tracks WHERE trail_doc_link_id(source_page_url) = :key",
    "hut": "SELECT id, name FROM trail_huts WHERE asset_id = CAST(:key AS bigint)",
    "campsite": "SELECT id, name FROM trail_campsites WHERE asset_id = CAST(:key AS bigint)",
}


def check_key(item_type: str, key: str) -> None:
    """422 if the key can't be one of this type's keys."""
    if not KEY_PATTERN[item_type].fullmatch(key):
        raise HTTPException(422, f"Not a {item_type} key: {key!r}")


def item_by_key(db: Session, item_type: str, key: str) -> RowMapping | None:
    return db.execute(text(ITEM_BY_KEY[item_type]), {"key": key}).mappings().first()


def require_item(db: Session, item_type: str, key: str) -> RowMapping:
    """The item, or 422 (bad key) / 404 (no such item): so user data only gets real
    items."""
    check_key(item_type, key)
    item = item_by_key(db, item_type, key)
    if item is None:
        raise HTTPException(404, f"No {item_type} with key {key}")
    return item
