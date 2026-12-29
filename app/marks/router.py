"""/api/trails/marks: the signed-in user's marks: "save" and "completed" (private,
step 12b-2) and "like" (step 12b-3).

    GET    /api/trails/marks                       all my marks (the app keeps them
                                                   in a set, to fill the card icons)
    PUT    /api/trails/marks/{type}/{key}/{mark}   turn a mark on
    DELETE /api/trails/marks/{type}/{key}/{mark}   turn it off

Private: every endpoint needs a signed-in user (401 otherwise), and answers are
never cached (app/core/cache.py). PUT and DELETE, not one "toggle" POST: both are
idempotent (sending one twice = sending it once), so a double click or a retry
after a network error can't flip a mark back.

Also the public numbers of items:

    GET    /api/trails/counts?items=track:<key>&items=hut:<key>   likes and
                                                   comments per item

Counts are a separate request from the result list on purpose: the list is cached
for an hour (the trail data changes a few times a year), but likes change all the
time. This answer is never cached, so after a like the number is right at once.

Cross-site requests: an HTML form can't send PUT or DELETE, a script on another
site needs CORS (which only allows our frontends), and the cookie is SameSite=Lax.
"""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query

from app.auth.sessions import CurrentUser
from app.comments.repository import comment_counts
from app.core.db import DbSession
from app.marks import repository
from app.marks.schemas import ItemCounts, Mark, MyMark
from app.trails.item_keys import KEY_PATTERN, check_key, require_item
from app.trails.schemas import ItemType

router = APIRouter(prefix="/api/trails/marks", tags=["trails: my marks"])
counts_router = APIRouter(prefix="/api/trails/counts", tags=["trails: counts"])

# One page of cards (the list's page size is at most 100)
MAX_COUNT_ITEMS = 100

ItemKey = Annotated[str, Path(max_length=32)]


@router.get("", response_model=list[MyMark])
def list_my_marks(user: CurrentUser, db: DbSession) -> list[MyMark]:
    """Newest first. Marks on items that are gone from the data are left out."""
    return [MyMark(**row) for row in repository.my_marks(db, user.id)]


@router.put("/{item_type}/{key}/{mark}", response_model=MyMark)
def add_mark(
    item_type: ItemType, key: ItemKey, mark: Mark, user: CurrentUser, db: DbSession
) -> MyMark:
    """Turns the mark on (it stays on if it already was). 404 if no item has this
    key, so the table only gets real items."""
    require_item(db, item_type, key)
    repository.add_mark(db, user.id, item_type, key, mark)
    db.commit()
    return MyMark(**repository.my_mark(db, user.id, item_type, key, mark))


@router.delete("/{item_type}/{key}/{mark}", status_code=204)
def remove_mark(
    item_type: ItemType, key: ItemKey, mark: Mark, user: CurrentUser, db: DbSession
) -> None:
    """Turns the mark off. 204 also when it was off, or the item is gone (so a
    user can still clear a mark on an item DOC removed)."""
    check_key(item_type, key)
    repository.remove_mark(db, user.id, item_type, key, mark)
    db.commit()


@counts_router.get("", response_model=list[ItemCounts])
def item_counts(
    db: DbSession,
    items: Annotated[
        list[str],
        Query(
            min_length=1,
            max_length=MAX_COUNT_ITEMS,
            description='"type:key", e.g. "hut:100065590"; repeat for each item',
        ),
    ],
) -> list[ItemCounts]:
    """The public numbers of these items, in the order asked (0 when none, also for
    a key that matches no item). No sign-in needed."""
    wanted: list[tuple[str, str]] = []
    for item in items:
        item_type, _, key = item.partition(":")
        if item_type not in KEY_PATTERN:
            raise HTTPException(422, f"Not an item: {item!r}")
        check_key(item_type, key)
        wanted.append((item_type, key))
    unique = list(dict.fromkeys(wanted))
    likes = repository.like_counts(db, unique)
    comments = comment_counts(db, unique)
    return [
        ItemCounts(type=t, key=k, likes=likes.get((t, k), 0), comments=comments.get((t, k), 0))
        for t, k in wanted
    ]
