# nz-data-backend

One API and one PostgreSQL + PostGIS database for my New Zealand open-data apps.

[![CI](https://github.com/alexpan2542-spec/nz-data-backend/actions/workflows/ci.yml/badge.svg)](https://github.com/alexpan2542-spec/nz-data-backend/actions/workflows/ci.yml)

| App | Live | Frontend repo |
|---|---|---|
| **KiwiTrail**: tracks, huts and campsites | https://kiwitrail.vercel.app | [kiwitrail-frontend](https://github.com/alexpan2542-spec/kiwitrail-frontend) |
| **NZ Schools & Suburbs**: schools, zones, rent and suburb facts | https://alexpan-nz.vercel.app/schools-suburbs | [nz-schools-suburbs](https://github.com/alexpan2542-spec/nz-schools-suburbs) |

**API:** https://api.kiwitrail.com (health check: [`/api/health`](https://api.kiwitrail.com/api/health))

## What's inside

- **FastAPI** (Python 3.15) with Pydantic models, one package per topic
  (`schools`, `areas`, `search`, `trails`, `auth`, `marks`, `comments`, `history`).
- **PostgreSQL 18 + PostGIS:** spatial queries (what's in the map view, which zone a
  point is in), `pg_trgm` for typo-tolerant search, plain SQL through SQLAlchemy `text()`.
- **Migrations** as numbered SQL files (`db/migrations/`), applied by a small runner.
- **ETL scripts** (`etl/`) that import open government data: Stats NZ census and
  boundaries, MBIE rents, Ministry of Education schools and zones, NZQA, ERO, DOC,
  LINZ and OpenStreetMap.
- **Sign in with Google**, shared by both apps: Google's ID token is checked on the
  server, then an httpOnly session cookie (only a hash of it is stored).
- **Tests:** about 390 pytest tests. CI (GitHub Actions) runs ruff, applies every
  migration to a fresh PostGIS, runs the tests that need no imported data, and builds
  the Docker image.
- **Deploy:** Docker Compose on a DigitalOcean Droplet: Caddy (automatic HTTPS) →
  API → PostGIS, with daily database backups. See [Server](#server-digitalocean-droplet).

How it was built, step by step, with the decisions and why: [docs/PLAN.md](docs/PLAN.md).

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

## Server (DigitalOcean Droplet)

Live at `https://api.kiwitrail.com`. Caddy (HTTPS) → API → PostGIS, all in Docker
in `/opt/nz-data`. One-time setup of a fresh Ubuntu 24.04 Droplet:
`ssh root@<droplet> 'bash -s' < deploy/server-setup.sh`.

Deploy a new version (by hand, until CD):

```bash
rsync -az --delete --exclude __pycache__ Dockerfile .dockerignore docker-compose.yml \
    docker-compose.prod.yml requirements.txt app db deploy root@<droplet>:/opt/nz-data/
ssh root@<droplet> 'cd /opt/nz-data && docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build'
```

The server's `.env` (database password, Google client IDs) lives only on the server.
Daily database backups: `/opt/nz-data/backups` (7 days), see `deploy/backup.sh`.

## Licence

The code is under the [MIT licence](LICENSE). Imported data keeps its source's
licence (mostly CC BY 4.0; OpenStreetMap: ODbL); each app's README lists its sources.
