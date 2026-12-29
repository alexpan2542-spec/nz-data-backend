"""Cache-Control header for API answers.

The data changes a few times a year, so browsers and CDNs may reuse answers
(settings.cache_max_age: 1 hour by default, 0 = never, for development).
"""

from fastapi import Request

from app.core.config import settings

NEVER_CACHED = {"/api/health"}
# Never stored by a browser or a CDN: answers about the signed-in user (a shared
# cache could otherwise give one user's answer to another), and like counts
# (they change all the time; after a like, the number must be right at once),
# and comments (they change, and each says whether it is the user's own),
# and the user's search history
PRIVATE_PREFIXES = (
    "/api/auth/",
    "/api/trails/marks",
    "/api/trails/counts",
    "/api/trails/comments",
    "/api/search-history",
)


async def cache_headers(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path.startswith(PRIVATE_PREFIXES):
        response.headers["Cache-Control"] = "no-store"
    elif (
        request.method == "GET"
        and path.startswith("/api/")
        and path not in NEVER_CACHED
        and response.status_code == 200
    ):
        response.headers["Cache-Control"] = (
            f"public, max-age={settings.cache_max_age}"
            if settings.cache_max_age > 0
            else "no-store"
        )
    return response
