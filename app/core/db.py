"""Database access with SQLAlchemy 2.0.

- The **engine** holds a connection pool: a few PostgreSQL connections opened
  once and lent out, because opening one per request is slow.
- A **Session** is one unit of work (one request). `get_db` gives each request
  its own session and always closes it (Spring equivalent: a request-scoped
  EntityManager injected with @Autowired).
"""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings

engine = create_engine(
    settings.database_url,
    echo=settings.sql_echo,
    pool_size=5,
    pool_pre_ping=True,  # test a connection before lending it; reconnect if stale
    pool_recycle=1800,  # replace connections older than 30 minutes
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    """Parent class for ORM models (simple CRUD tables)."""


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request, closed afterwards."""
    with SessionLocal() as session:
        yield session


# Type shortcut for routers: `def endpoint(db: DbSession): ...`
DbSession = Annotated[Session, Depends(get_db)]
