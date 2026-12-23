"""Cache-Control header for API answers.

The data changes a few times a year, so browsers and CDNs may reuse answers
(settings.cache_max_age: 1 hour by default, 0 = never, for development).
"""

from fastapi import Request

from app.core.config import settings

NEVER_CACHED = {"/api/health"}


async def cache_headers(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if (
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
