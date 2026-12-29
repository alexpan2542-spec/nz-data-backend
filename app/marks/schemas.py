from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.trails.schemas import ItemType

# "save": I want to do it; "completed": I have done it (both private);
# "like": the heart, whose number is public (ItemCounts)
Mark = Literal["save", "completed", "like"]


class MyMark(BaseModel):
    """One of the signed-in user's marks, with the item as it is now (its id and
    name today, for the link and the list)."""

    type: ItemType
    key: str  # the item's stable key (migration 015)
    mark: Mark
    created_at: datetime
    id: int  # GET /api/trails/items/{type}/{id}
    name: str


class ItemCounts(BaseModel):
    """The public numbers of one item (GET /api/trails/counts)."""

    type: ItemType
    key: str
    likes: int
    comments: int
