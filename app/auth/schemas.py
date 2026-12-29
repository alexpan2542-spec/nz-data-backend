"""Request and response models for /api/auth."""

from pydantic import BaseModel, Field


class GoogleSignIn(BaseModel):
    """What the browser got from Google's sign-in pop-up."""

    # The ID token (a JWT). Google calls it "credential" in its JavaScript library.
    credential: str = Field(min_length=20, max_length=4096)


class User(BaseModel):
    """The signed-in user, as the app shows them (no Google id, no dates)."""

    id: int
    email: str
    name: str | None
    picture_url: str | None
