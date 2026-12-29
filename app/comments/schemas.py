import re
from datetime import datetime

from pydantic import BaseModel, field_validator

MAX_LENGTH = 1000


class CommentText(BaseModel):
    """The body of POST and PATCH: what the user typed."""

    body: str

    @field_validator("body")
    @classmethod
    def tidy(cls, body: str) -> str:
        """Windows line ends -> \\n, no spaces around, at most one empty line in a
        row; then 1-1000 characters (the same limit as the database's CHECK)."""
        body = body.replace("\r\n", "\n").replace("\r", "\n").strip()
        body = re.sub(r"\n{3,}", "\n\n", body)
        if not body:
            raise ValueError("A comment can't be empty")
        if len(body) > MAX_LENGTH:
            raise ValueError(f"A comment can be at most {MAX_LENGTH} characters")
        return body


class Author(BaseModel):
    """Who wrote a comment, as everyone sees them: name and photo, never the email."""

    name: str
    picture_url: str | None


class Comment(BaseModel):
    id: int
    body: str  # plain text; show it as text (never as HTML)
    created_at: datetime
    edited_at: datetime | None  # None = never edited
    author: Author
    mine: bool  # written by the signed-in user: they may edit or delete it


class CommentPage(BaseModel):
    """Newest first. For the next page: ?before=<the last comment's id>."""

    comments: list[Comment]
    has_more: bool
