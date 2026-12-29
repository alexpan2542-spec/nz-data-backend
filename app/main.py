"""FastAPI application: the entry point (Spring equivalent: the @SpringBootApplication class).

Run locally (from this folder):
    .venv/bin/uvicorn app.main:app --reload --port 8001
Then open http://127.0.0.1:8001/docs
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from sqlalchemy import text

from app.areas.router import router as areas_router
from app.auth.router import router as auth_router
from app.comments.router import router as comments_router
from app.core.cache import cache_headers
from app.core.config import settings
from app.core.db import DbSession, engine
from app.history.router import router as history_router
from app.marks.router import counts_router
from app.marks.router import router as marks_router
from app.schools.router import router as schools_router
from app.search.router import router as search_router
from app.trails.router import router as trails_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Code before `yield` runs once at start-up; code after it runs at shutdown.
    yield
    engine.dispose()  # close the pooled connections


app = FastAPI(
    title="NZ Data API",
    description="One API for NZ open-data apps: schools & suburbs, and KiwiTrail.",
    version="0.1.0",
    lifespan=lifespan,
)

# CORS: browsers block calls from one origin (localhost:5173) to another
# (localhost:8001) unless the API says that origin is allowed.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    # POST/DELETE: sign in, sign out. Credentials: let the browser send the
    # session cookie (only to the origins listed above, never to "*").
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["*"],
    allow_credentials=True,
)
# Compress answers bigger than 1 kB (GeoJSON shrinks to about a quarter).
app.add_middleware(GZipMiddleware, minimum_size=1000)
app.middleware("http")(cache_headers)

# One router per topic
app.include_router(areas_router)
app.include_router(auth_router)
app.include_router(marks_router)
app.include_router(counts_router)
app.include_router(comments_router)
app.include_router(history_router)
app.include_router(schools_router)
app.include_router(search_router)
app.include_router(trails_router)


@app.get("/api/health", tags=["health"])
def health(db: DbSession) -> dict[str, str]:
    """Is the API up, can it reach the database, and is PostGIS installed?"""
    postgis = db.execute(text("SELECT postgis_lib_version()")).scalar_one()
    return {"status": "ok", "postgis": postgis}
