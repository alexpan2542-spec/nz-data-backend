from datetime import datetime
from typing import Literal

from pydantic import BaseModel

# Which frontend the history belongs to (migration 021). Only one for now.
HistoryApp = Literal["schools"]
# The kinds of item the Schools search returns (types/search.ts in the frontend)
HistoryItemType = Literal["city", "suburb", "school"]

# How many recent searches each user keeps per app (older ones are deleted)
MAX_HISTORY = 8


class HistoryItem(BaseModel):
    """One recent search: the frontend finds the item in its search index by
    (type, id), so it can show it and open it like a fresh search."""

    type: HistoryItemType
    id: int
    name: str
    searched_at: datetime
