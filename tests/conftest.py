"""Shared test fixtures. Tests use the local `nzgeo` database (run the ETL first)."""

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app

HAMILTON_BBOX = "175.20,-37.83,175.33,-37.73"


@pytest.fixture(scope="session")
def client():
    # `with` runs the app's lifespan (start-up and shutdown code).
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def db():
    """Direct database access, to look up test data (ids, names)."""
    with psycopg.connect(settings.psycopg_dsn) as conn:
        yield conn


def school_id(db, name: str) -> int:
    return db.execute(
        "SELECT id FROM school_directory WHERE name = %s AND status = 'open'", (name,)
    ).fetchone()[0]


def first_id(db, sql: str) -> int:
    """The id from a one-column query (picks an example school for a test)."""
    return db.execute(sql).fetchone()[0]
