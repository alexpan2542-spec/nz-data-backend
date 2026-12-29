"""/api/search-history: the signed-in user's recent searches, per app (only NZ
Schools & Suburbs for now).

    GET    /api/search-history/{app}              my recent searches, newest first
    PUT    /api/search-history/{app}/{type}/{id}  I picked this item in the search
    DELETE /api/search-history/{app}/{type}/{id}  remove one
    DELETE /api/search-history/{app}              clear them all

Private: every endpoint needs a signed-in user (401 otherwise), and answers are
never cached (app/core/cache.py). PUT, not POST: picking the same place twice
leaves one row (moved to the top), so a retry can't add a copy. The name is
looked up here, not sent by the browser, so a row is always a real item.
"""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Path

from app.auth.sessions import CurrentUser
from app.core.db import DbSession
from app.history import repository
from app.history.schemas import HistoryApp, HistoryItem, HistoryItemType

router = APIRouter(prefix="/api/search-history", tags=["search history"])

ItemId = Annotated[int, Path(gt=0, le=2_147_483_647)]  # a Postgres integer


@router.get("/{app}", response_model=list[HistoryItem])
def list_my_history(app: HistoryApp, user: CurrentUser, db: DbSession) -> list[HistoryItem]:
    return [HistoryItem(**row) for row in repository.my_history(db, user.id, app)]


@router.put("/{app}/{item_type}/{item_id}", status_code=204)
def add_search(
    app: HistoryApp, item_type: HistoryItemType, item_id: ItemId, user: CurrentUser, db: DbSession
) -> None:
    """Saves the search (or moves it to the top). 404 if there is no such item."""
    name = repository.item_name(db, item_type, item_id)
    if name is None:
        raise HTTPException(404, f"No {item_type} with id {item_id}")
    repository.add_search(db, user.id, app, item_type, item_id, name)
    db.commit()


@router.delete("/{app}/{item_type}/{item_id}", status_code=204)
def remove_search(
    app: HistoryApp, item_type: HistoryItemType, item_id: ItemId, user: CurrentUser, db: DbSession
) -> None:
    repository.remove_search(db, user.id, app, item_type, item_id)
    db.commit()


@router.delete("/{app}", status_code=204)
def clear_history(app: HistoryApp, user: CurrentUser, db: DbSession) -> None:
    repository.clear_history(db, user.id, app)
    db.commit()
