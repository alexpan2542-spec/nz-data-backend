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
