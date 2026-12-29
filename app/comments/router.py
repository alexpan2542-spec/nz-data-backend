"""/api/trails/comments: comments on tracks, huts and campsites (step 12b-4).

    GET    /api/trails/comments/{type}/{key}?before=&limit=   newest first, paged
    POST   /api/trails/comments/{type}/{key}                  write one (sign-in)
    PATCH  /api/trails/comments/{id}                          edit my own
    DELETE /api/trails/comments/{id}                          delete my own

Reading is public; writing needs a signed-in user (401). Only the author may edit
or delete (403). Answers are never cached: they change, and each comment says
whether it is "mine".

Spam limit: at most RATE_LIMIT comments per user per RATE_WINDOW seconds (429).
Comments are plain text: the frontend shows them as text, never as HTML, so a
comment can't run a script in other users' browsers (XSS).
"""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query, Response

from app.auth.sessions import CurrentUser, OptionalUser
from app.comments import repository
from app.comments.schemas import Author, Comment, CommentPage, CommentText
from app.core.db import DbSession
from app.trails.item_keys import check_key, require_item
from app.trails.schemas import ItemType

router = APIRouter(prefix="/api/trails/comments", tags=["trails: comments"])

RATE_LIMIT = 5
RATE_WINDOW = 60  # seconds

ItemKey = Annotated[str, Path(max_length=32)]


def to_comment(row, user_id: int | None) -> Comment:
    return Comment(
        id=row["id"],
        body=row["body"],
        created_at=row["created_at"],
        edited_at=row["edited_at"],
        author=Author(name=row["author_name"], picture_url=row["author_picture_url"]),
        mine=row["user_id"] == user_id,
    )


def own_comment(db: DbSession, comment_id: int, user_id: int):
    """The comment, if it exists (404) and the user wrote it (403)."""
    row = repository.comment_by_id(db, comment_id)
    if row is None:
        raise HTTPException(404, "No such comment")
    if row["user_id"] != user_id:
        raise HTTPException(403, "Only the author can change a comment")
    return row


@router.get("/{item_type}/{key}", response_model=CommentPage)
def list_comments(
    item_type: ItemType,
    key: ItemKey,
    db: DbSession,
    user: OptionalUser,
    before: Annotated[int | None, Query(gt=0, description="the last id you have")] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> CommentPage:
    """An unknown item just has no comments (an empty page, not 404)."""
    check_key(item_type, key)
    rows = repository.comments_of(db, item_type, key, before, limit + 1)  # +1: more?
    user_id = user.id if user else None
    return CommentPage(
        comments=[to_comment(r, user_id) for r in rows[:limit]],
        has_more=len(rows) > limit,
    )


@router.post("/{item_type}/{key}", response_model=Comment, status_code=201)
def write_comment(
    item_type: ItemType, key: ItemKey, text: CommentText, user: CurrentUser, db: DbSession
) -> Comment:
    require_item(db, item_type, key)
    if repository.recent_comments_by(db, user.id, RATE_WINDOW) >= RATE_LIMIT:
        raise HTTPException(429, "Too many comments: wait a minute and try again")
    comment_id = repository.add_comment(db, user.id, item_type, key, text.body)
    db.commit()
    return to_comment(repository.comment_by_id(db, comment_id), user.id)


@router.patch("/{comment_id}", response_model=Comment)
def edit_comment(
    comment_id: Annotated[int, Path(gt=0)], text: CommentText, user: CurrentUser, db: DbSession
) -> Comment:
    own_comment(db, comment_id, user.id)
    repository.edit_comment(db, comment_id, text.body)
    db.commit()
    return to_comment(repository.comment_by_id(db, comment_id), user.id)


@router.delete("/{comment_id}", status_code=204)
def delete_comment(
    comment_id: Annotated[int, Path(gt=0)], user: CurrentUser, db: DbSession
) -> Response:
    own_comment(db, comment_id, user.id)
    repository.delete_comment(db, comment_id)
    db.commit()
    return Response(status_code=204)
