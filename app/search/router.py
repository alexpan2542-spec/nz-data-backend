"""/api/search-index: everything the search box can find, in one download."""

from fastapi import APIRouter

from app.core.db import DbSession
from app.search.index import build_index
from app.search.schemas import SearchIndex

router = APIRouter(prefix="/api", tags=["search"])


# exclude_none: items without a bbox (schools) don't send "bbox": null, which keeps the
# download smaller.
@router.get("/search-index", response_model=SearchIndex, response_model_exclude_none=True)
def search_index(db: DbSession) -> SearchIndex:
    """Everything the search box can find, grouped by type (cities, suburbs, schools).
    Load it once and filter in the browser. Cached for an hour and sent gzipped."""
    return build_index(db)
