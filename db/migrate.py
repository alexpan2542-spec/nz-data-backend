"""Apply database migrations: every db/migrations/NNN_*.sql file, once, in order.

Usage (from the project folder):
    .venv/bin/python -m db.migrate            # apply new migrations
    .venv/bin/python -m db.migrate --status   # list applied / pending

Applied files are recorded in meta_migrations. Each file runs in its own
transaction: if it fails, nothing from that file is kept. Never edit a migration
that has been applied: add a new file instead.
(Spring equivalent: Flyway, which does the same with V1__name.sql files.)
"""

import sys
from pathlib import Path

import psycopg

from app.core.config import settings

MIGRATIONS = Path(__file__).parent / "migrations"


def main() -> None:
    files = sorted(MIGRATIONS.glob("[0-9][0-9][0-9]_*.sql"))
    with psycopg.connect(settings.psycopg_dsn, autocommit=True) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS meta_migrations (
                filename   text PRIMARY KEY,
                applied_at timestamptz NOT NULL DEFAULT now()
            )""")
        applied = {r[0] for r in conn.execute("SELECT filename FROM meta_migrations")}

        if "--status" in sys.argv:
            for f in files:
                print(("applied  " if f.name in applied else "PENDING  ") + f.name)
            return

        pending = [f for f in files if f.name not in applied]
        if not pending:
            print("Database is up to date.")
        for f in pending:
            print(f"Applying {f.name} ...")
            with conn.transaction():
                conn.execute(f.read_text())
                conn.execute("INSERT INTO meta_migrations (filename) VALUES (%s)", (f.name,))
        if pending:
            print(f"Done: {len(pending)} migration(s) applied.")


if __name__ == "__main__":
    main()
