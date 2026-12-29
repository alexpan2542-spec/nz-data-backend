# nz-data-backend

One FastAPI backend and one PostgreSQL + PostGIS database (`nzgeo`) for several
New Zealand open-data apps:

- **NZ Schools & Suburbs**: schools, school zones, suburb facts and rent (in progress)
- **KiwiTrail**: tracks, huts and campsites (moving here later)

## Layout

```
app/
  main.py        app, middleware, routers
  core/          config, database (SQLAlchemy), cache headers
  <topic>/       one package per topic: router.py, schemas.py, repository.py
db/migrations/   SQL migrations
etl/             import scripts, grouped by topic
tests/
```

Tables live in `public` with a topic prefix: `school_`, `area_`, `census_`,
`rent_`, `trail_`, `meta_`.

## Run locally

```bash
createdb nzgeo && psql -d nzgeo -c "CREATE EXTENSION postgis"
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
cp .env.example .env
.venv/bin/python -m db.migrate                         # create / update the tables
.venv/bin/uvicorn app.main:app --reload --port 8001   # http://127.0.0.1:8001/docs
```

## Checks

```bash
.venv/bin/ruff format app tests && .venv/bin/ruff check app tests && .venv/bin/pytest -q
```

Tests marked `needs_data` need the imported data (schools, suburbs, trails) and run
on your own machine only. CI (GitHub Actions, `.github/workflows/ci.yml`) runs ruff,
applies every migration to a fresh PostGIS, runs `pytest -m "not needs_data"`, and
checks that the Docker image builds.

## Docker

The API and PostgreSQL + PostGIS in containers. Put `POSTGRES_PASSWORD` in `.env`
first (see `.env.example`).

```bash
docker compose up --build -d     # db, then migrations, then the API
curl localhost:8080/api/health   # API: http://localhost:8080/docs
docker compose logs -f api
docker compose down              # stop (the data stays; `down -v` deletes it)
```

The container database starts with the tables but no data. To copy your local
data in (port 5433 is the container's Postgres):

```bash
pg_dump -Fc -d nzgeo -f /tmp/nzgeo.dump
pg_restore -h localhost -p 5433 -U nzgeo -d nzgeo --clean --if-exists --no-owner /tmp/nzgeo.dump
```

One error is expected and harmless: `cannot drop extension postgis because other
objects depend on it` (the PostGIS image also installs `postgis_topology`).
