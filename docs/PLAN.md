# nz-data-backend: Project Plan

One backend for Alex's NZ open-data apps: **NZ Schools & Suburbs** (first) and **KiwiTrail** (next).

A map app that helps **new international families in NZ** choose where to rent:
typical rent by area, schools, school zones, and (later) bus routes and services nearby.

Part of Alex's NZ geo-data showcase (with KiwiTrail and others).

---

## ▶️ Resume here (updated 2026-12-25)

### Next step
**Step 12** (KiwiTrail user features) when Alex says "step 12". The full list is in **Steps** below: 17 steps, 11 done. Alex is rebuilding `kiwitrail-frontend` from scratch (map + search panel layout done, 2026-12-23); the search API for it is ready (step 11). Filter design decided 2026-12-25 and its backend built 2026-12-27 (see **KiwiTrail filters: design**).

### Current state
| Part | State |
|---|---|
| Backend | `~/Projects/nz-data-backend` (GitHub, private): schools, areas, search, trails modules + `etl/trails/`; 177 pytest tests; ruff |
| Database | `nzgeo` (local), all tables in `public` with topic prefixes (`school_`, `area_`, `census_`, `rent_`, `meta_`, `trail_`) |
| Frontend | `~/Projects/nz-schools-suburbs` (GitHub, private): Alex's work; Claude helps only when asked |
| KiwiTrail | old app in `~/Projects/kiwitrail`, live on the Droplet. New: `trail_*` tables rebuilt from the sources by `etl.trails.rebuild_all` (~1 min) |

### How to run
```bash
cd ~/Projects/nz-data-backend && .venv/bin/uvicorn app.main:app --reload --port 8001   # API, /docs
cd ~/Projects/nz-schools-suburbs && npm run dev                                       # :5173 → /schools-suburbs
```

### Open items
1. Zone licence: confirm on the Education Counts page (assumed CC BY 4.0).
2. Ideas with no step yet: buses (Busit GTFS; needs source URL + licence), ECE centres (data.govt.nz), address search (LINZ), i18n.
3. ✅ KiwiTrail: facilities and peaks on the map at zoom ≥ 13: built 2026-12-29. See **KiwiTrail map facilities: design**.
4. KiwiTrail: DOC pages for the detail page (text + photos): **all 5 steps built 2026-12-26/27** (fetch, parse, load, detail API, frontend detail page). See **KiwiTrail: photos from DOC pages**.
5. ~~KiwiTrail filters not applied by the backend~~ **fixed 2026-12-27**: `/items` and `/markers` take the filter params (see **KiwiTrail filters: design**, "Built"). The frontend's comment in `type/SearchFilter.ts` ("the API ignores these params") is now out of date (Alex's file).

### Environment notes (Alex's Mac)
- Homebrew: **upgrading one package can break others** (happened 3 times on 2026-12-20: GDAL,
  PostGIS, Node). Prefer `brew upgrade` for everything; fix with `brew reinstall <pkg>`.
  Now: PostgreSQL 18.7, PostGIS 3.7, GDAL 3.13, Node 26.15, Python 3.15 (Homebrew; conda
  `(base)` is also installed: deactivate it before creating venvs).
- Backup of the PostgreSQL data folder before the upgrade: `~/Backups/postgresql18-data-2026-12-20.tar.gz`.
- Git identity is the personal account (`alexpan2542-spec`, noreply email). gh active account:
  `alexpan2542-spec`.

---

## Decisions made (2026-12-19)

| Topic | Decision | Why |
|---|---|---|
| Database | PostgreSQL + PostGIS | Spatial queries (`ST_Contains`, `ST_DWithin`); Alex's experience |
| Database layout | **One database `nzgeo` for all apps**; all tables in `public` with a **topic prefix**: `school_`, `area_`, `census_`, `rent_`, `trail_`, `meta_` (decided 2026-12-23, replaces "one schema per project" / `newhere`) | Census, suburb and rent tables serve every app, so they don't belong to one app's schema; prefixes group tables by what they're for. KiwiTrail already uses prefixes (`kiwi_` → `trail_`) |
| DB layer | **SQLAlchemy 2.0** (engine + pool, `Session` via `Depends`); plain SQL through `text()` for heavy PostGIS / ranking queries; ORM models for simple CRUD tables. ETL keeps psycopg `COPY` for bulk loads (decided 2026-12-23) | One style for every app, the same as KiwiTrail |
| Backend | Python + FastAPI | Best geo tooling for importing data (GeoPandas, Shapely, pyproj, GDAL/`ogr2ogr`); Alex knows FastAPI from KiwiTrail; auto API docs at `/docs` |
| Frontend | React + TypeScript + Leaflet or MapLibre | From the React learning plan |
| Build order | **Thin vertical slices**: DB → API → UI for one feature, then the next | Backend first inside each slice, but never all backend before any UI |
| First area | **Hamilton** for the UI and testing; the database holds **all of NZ** (only ~2,600 schools, 1,330 zones) | Alex lives there and can check results. Importing everything keeps the "missing = closed" rule simple; the API filters by bbox |
| Storage CRS | Store geometry in **NZTM (EPSG:2193)**; send **WGS84 (EPSG:4326)** GeoJSON to the map | NZTM is in metres, so distances are accurate and fast |
| Commute times | **Version 2** | Needs a routing engine (e.g. OpenTripPlanner + GTFS + OSM) or a paid API. V1 shows "bus stops within 500 m" instead |
| Portal page | Lives **in the NZ Schools & Suburbs frontend repo** (at `/`), not in a repo of its own: a landing page that lists all of Alex's projects (this app, KiwiTrail, later ones) and links to each (re-confirmed 2026-12-23) | No extra project to maintain; one deploy |
| Extra layers | Add one at a time, through a **layer registry** (one config per dataset) | Avoid "the more the better" scope creep |
| Repos | **One backend repo for all apps** (FastAPI + DB migrations + ETL, working name `nz-data-backend`) + **one repo per frontend** (this app, KiwiTrail, …). Inside the backend: one package per **topic** (`schools/`, `areas/`, `search/`, later `trails/`), each with `router.py` (controller), `schemas.py`, `repository.py`; shared `core/` (config, DB, geo, cache); API paths stay `/api/schools/…`, `/api/areas/…` (decided 2026-12-23, replaces "one backend per project") | One deploy, one set of DB code to learn and maintain; frontends stay small and easy for reviewers to read |
| KiwiTrail | Rebuild its frontend later; rename its tables `kiwi_*` → `trail_*` in `nzgeo` and move its API into the shared backend (`trails/`) | One database and one API for every app |
| Hosting | Frontends + portal on **Vercel**; the shared backend + **PostgreSQL + PostGIS** on the **DigitalOcean Droplet** (Docker Compose + Nginx); **one database `nzgeo`**; only the finished tables go live (imports run on the Mac); code on **GitHub** (re-confirmed 2026-12-23) | Simple and cheap; AWS is learned separately later |
| Current focus | **Learn React** while building; keep everything else simple. AWS later (first idea: DB backups / raw data in S3) | Alex's choice, 2026-12-19 |

Project, folder and GitHub repo name: **nz-i-am-new-here**, **private** until Slice 1 works and the README is ready; on Alex's personal GitHub account, not AlexPacala (decided 2026-12-20). `CLAUDE.md` and `INTERVIEW-QUESTIONS.md` stay local (in `.gitignore`).

URL layout (decided 2026-12-21): **paths in one Vercel app**: the showcase at `/`, this app at `/i-am-new-here`, renamed to `/schools-suburbs` in the new repo (React Router, lazy-loaded). KiwiTrail keeps its own deploy (`kiwitrail.vercel.app`) and is linked from the showcase. `frontend/vercel.json` rewrites page URLs to `index.html`. Still open: the API URL on the Droplet (e.g. `api.` subdomain).

---

## Restructure plan: one backend + several frontends (planned 2026-12-23, one step list since 2026-12-23)

Goal:

| Repo (GitHub) | What's in it | Deployed to |
|---|---|---|
| `nz-data-backend` | FastAPI backend for **all** apps + `db/migrations` + `etl/` | DigitalOcean Droplet (Docker Compose + Nginx) |
| `nz-schools-suburbs` | Portal page at `/` + the Schools & Suburbs app at `/schools-suburbs` | Vercel |
| `kiwitrail-frontend` (to create) | The new KiwiTrail frontend, recoded by Alex | Vercel |
| `kiwitrail` (old) | The old KiwiTrail app (frontend + backend): archived or pointed to the new repos at the end | — |

Everything is built and tested **on the Mac first**; then the Droplet is wiped and the new setup deployed **once**. KiwiTrail has **no real user data**, so nothing is copied from the server.

### Steps
Claude builds them **one step at a time, only when Alex names the step** (decided 2026-12-23). Alex builds the frontends alone (see below).

| Step | What | Done when |
|---|---|---|
| 1 ✅ | Skeleton: `pyproject.toml`, venv, `app/core/` (config, SQLAlchemy engine + `get_db`), `main.py` with `/api/health`, `.env.example`; create DB `nzgeo` + PostGIS | `pytest` passes, `/api/health` says the DB is reachable |
| 2 ✅ | `db/migrate.py` + fresh migrations `001_meta` … `006_school_facts` with the new table names (below) | `\dt` in `nzgeo` shows every table |
| 3 ✅ | ETL: areas + census (`etl/areas/`, `etl/census/`) | row counts match the prototype |
| 4 ✅ | ETL: rent + schools + school facts (`etl/rent/`, `etl/schools/`, the `build_*` scripts) | row counts and spot checks match |
| 5 ✅ | `schools/` module (list by bbox, detail, zones, dashboard) + tests | answers match the prototype API |
| 6 ✅ | `areas/` (map + suburb panel at `/api/areas/{id}`) + `search/` + tests | answers match the prototype API |
| 7 ✅ | Point the frontend at the new API; check every screen | no visible difference |
| 8 ✅ | KiwiTrail data: migrations for the `trail_*` tables; load the public data (tracks, routes, 3D, huts, campsites, regions, gazetteer, OSM facilities, weather stations) from `~/Projects/kiwitrail/backend` | row counts match the old `kiwi_*` tables |
| 9 ✅ | KiwiTrail import scripts → `etl/trails/` (incl. the 8 m DEM elevation) | a fresh run rebuilds the tables |
| 10 ✅ | KiwiTrail read-only API in `app/trails/` (`/api/trails/…`): map, tracks, routes, 3D, regions, weather | answers match the old API |
| 11 ✅ | KiwiTrail search, redesigned (2026-12-23): one search index (`trail_search_index`, migration 008, `etl/trails/build_search_index.py`), `GET /api/trails/search` (dropdown as you type) and `GET /api/trails/items` (items in an area, paged) | real examples rank well, tests pass (replaces the old fuzzy `POST /search/*` on purpose) |
| 12 | KiwiTrail user features: ✅ Google sign-in (12a, 2026-12-27); ✅ stable item keys (12b-1, 2026-12-28); ✅ save/completed (12b-2, 2026-12-28); ✅ likes + like count (12b-3, 2026-12-29); ✅ comments + comment count (12b-4, 2026-12-29); image uploads later. Decided 2026-12-29: the heart is a Twitter-style like with a public count; save and completed stay private (no counts); no star ratings | tests pass |
| 13 | KiwiTrail tests + compare every endpoint with the old API | all green |
| 14 | `Dockerfile`, `docker-compose.yml` (API + PostGIS), GitHub Actions (backend: ruff + pytest; frontends: build + lint) | `docker compose up` works on the Mac |
| | **Step 14 started 2026-12-29:** `Dockerfile` (python:3.15-slim, non-root, healthcheck), `.dockerignore`, `docker-compose.yml` (db `postgis/postgis:18-3.7` (amd64 only: Rosetta on the Mac), `migrate` once, `api` on 127.0.0.1:8000; db on 127.0.0.1:5433; `POSTGRES_PASSWORD` in `.env`), `.github/workflows/ci.yml` (lint, test on a fresh PostGIS with `-m "not needs_data"`, docker build) + `ci.yml` in both frontends (npm ci, lint, build). 164 tests marked `needs_data` (fail on an empty DB); CI runs the other 229. Later: a small seed dataset so the data tests run in CI too. **Checked on the Mac (2026-12-29):** `docker compose up --build -d` → db healthy, migrate exit 0, api healthy on 127.0.0.1:8080 (8000 was taken by another local server), runs as user `api`; image 428 MB. Local data copied in (pg_dump 219 MB → pg_restore, row counts identical); all 394 tests pass against the container DB (17.6 s vs 9.8 s: PostGIS runs under Rosetta). **CI on GitHub: green on the first run (2026-12-29, commit 6be1449):** lint 30 s, test 48 s (23 migrations on a fresh PostGIS, 229 passed, 164 deselected), docker 32 s; both frontends build + lint green. Idea for step 15: CD (image to GHCR, deploy job over SSH as a `deploy` user, health check, rollback by tag). | |
| 15 | Server: DigitalOcean **Rebuild** (same IP, so no DNS change); check RAM (~2 GB, add swap if needed); Docker Compose with the API + `nzgeo` (finished tables only: `pg_dump` on the Mac → `pg_restore`); Nginx `api.<domain>` with HTTPS; CORS for the frontends; nightly `pg_dump` | `https://api.<domain>/api/health` is OK |
| | **Step 15 done 2026-12-29:** Droplet rebuilt (Ubuntu 24.04, same IP, 1 vCPU / 1 GB, no backup of the old app on Alex's choice). SSH key added through the Web Console (rebuild didn't keep it). `deploy/server-setup.sh`: updates + unattended-upgrades, 2 GB swap (swappiness 10), ufw 22/80/443 only (old open 5432 gone), **SSH keys only** (`00-keys-only.conf`; checked: server offers only publickey), Docker 29 + Compose 2.40 from Ubuntu. `/opt/nz-data` (rsync of Dockerfile, compose files, app, db, deploy; `.env` 600 with a new random DB password made on the server + GOOGLE_CLIENT_IDS). `docker-compose.prod.yml` adds **Caddy** (not Nginx: auto HTTPS, `deploy/Caddyfile`), Let's Encrypt cert valid to 2027-03-29, behind Cloudflare proxy. Data: pg_dump **without user_* rows** → pg_restore (22 s; counts identical; live starts with 0 accounts). `https://api.kiwitrail.com/api/health` → 200. Daily backup 03:30 UTC (`deploy/backup.sh`, keeps 7, 219 MB each; on the same server only: copy off-site later). **To check (Alex):** Cloudflare SSL/TLS mode = Full (strict). **Deploy by hand for now:** rsync + `docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build`; CD later. | |
| 16 | Vercel: deploy `nz-schools-suburbs` and `kiwitrail-frontend`, set `VITE_API_URL`, update the Google sign-in allowed origins | both apps work live |
| | **Step 16 done 2026-12-29:** `vercel.json` in both frontends: `/api/:path*` → `https://api.kiwitrail.com/api/:path*` (same-site for the browser: no CORS, first-party session cookie) + SPA fallback. Vercel project **kiwitrail** relinked from the old `kiwitrail` repo to `kiwitrail-frontend` (Root Directory `frontend` → empty, Vite), env `VITE_LINZ_API_KEY` + `VITE_GOOGLE_CLIENT_ID` (Alex) → **https://kiwitrail.vercel.app**. New project **nz-schools-suburbs** → **https://nz-schools-suburbs.vercel.app** (no env yet). Both checked live (map, search, detail + photos, API through the rewrite). **Open:** test Google sign-in on kiwitrail.vercel.app (Alex; origin added in Google Cloud); Schools needs its own Google client ID; old `VITE_BACKEND_URL` env can go. | |
| 17 | Go public: READMEs (the backend lists every app; each frontend links the API and its live demo), make the repos public, archive or update the old `kiwitrail` repo, update the portal page and LinkedIn/CV links | the portfolio links work |
| | **Step 17 (repos) done 2026-12-29:** full-history secret scan of the 3 repos: clean (only `change-me` and the old DB name). READMEs (live links, CI badge, screenshot without third-party photos, what/tech/how/run/credits), MIT `LICENSE` (Alex Pan), `PLAN.md` → `docs/PLAN.md`. Portfolio page: Schools live + GitHub link, KiwiTrail → `kiwitrail-frontend`, current features, new screenshot. **nz-data-backend, kiwitrail-frontend, nz-schools-suburbs are PUBLIC; the old `kiwitrail` repo is PRIVATE.** CI green on all three. **Homepage address (Alex, 2026-12-29): https://alexpan-nz.vercel.app** (added to the nz-schools-suburbs Vercel project; the old nz-schools-suburbs.vercel.app still works). Schools app: alexpan-nz.vercel.app/schools-suburbs. **Still to do before the LinkedIn post (Alex's choice):** rate limits, privacy page, admin delete for comments; then LinkedIn/CV text (Alex approves); pin the repos (Alex); optional: turn on GitHub secret scanning + push protection. | |

**17 steps: 11 done, 6 to go.**

**Alex's own work (not numbered, any time before step 16):** recode `kiwitrail-frontend` against the new `/api/trails/…` API. Notes for the frontends:
- The local API runs on port **8001** (`vite.config.ts` proxy, or `VITE_API_URL`).
- The suburb panel is `GET /api/areas/{id}` (was `/api/areas/{id}/rent`); same JSON.
- KiwiTrail URLs (step 10; same JSON as before): `/track-info/{id}` → `/api/trails/tracks/{id}` (+ `weather_url`), `/track-routes/{id}` → `/api/trails/tracks/{id}/routes`, `/tracks/{id}/3d` → `/api/trails/tracks/{id}/3d`, `/regions/{code}` → `/api/trails/regions/{code}`, new `/api/trails/regions` (list for the picker), `/map` → `/api/trails/elevation-tiles`. Unknown ids are now **404** (was `null`, `[]`, an empty collection, or a 500).
- KiwiTrail search (step 11, new design, not the old POST): `GET /api/trails/search?q=tong&lat=…&lng=…&limit=8` → `[{kind, type, label, id, name, context, lat, lng, bbox}]` (`kind` "item" = open it, "place" = move the map + list nearby; `bbox` [w,s,e,n] or null); `GET /api/trails/items?bbox=w,s,e,n` **or** `?lat=…&lng=…&radius_km=10`, plus `types=track&types=hut`, `page`, `page_size` → `{items, total, page, page_size}` (nearest first when lat/lng given, with `distance_m`).
- The dashboard no longer sends `demand` (or its `compared_with`, `degree_percent`, `no_qualification_percent`); drop them from `types/dashboard.ts`.

**Later (no step yet):** i18n (English + Chinese); see interview question #35.

### Reference

Step 8 result (2026-12-23): migration `007_trails.sql` + `etl/trails/load_from_kiwitrail.py`. Source: the **Droplet** (later KiwiTrail work was done there; the local `kiwi_*` tables are older). Dump: `data/raw/kiwitrail/kiwi_live-2026-12-23.dump` (49 MB, all 14 `kiwi_*` tables of the Droplet DB `superpan`), restored locally as `kiwitrail_live` (dropped 2026-12-27; restore it from the dump to run the script again). 11 tables copied, every row identical (checksums), old ids kept. Geometry stays EPSG:4326. Compared with the old local data, the Droplet had: `niwa_weather_url` on tracks/huts/campsites (copied), `kiwi_track_3d` with 2,820 3D lines (copied), `kiwi_track_route.elevation_profile_2` (empty, unused: left out), and the user tables `kiwi_user_comments` (5), `kiwi_user_favourites` (2), `kiwi_home_visits` (35): test data, for step 12. Notes:
- The Droplet's code (`/root/kiwitrail`) = GitHub one commit behind, no local changes: nothing to copy.
- The DEM GeoTIFFs (15 GB) exist **only** on the Mac (`~/Downloads/lds-nz-8m-digital-elevation-model-2012-GTiff/`). Step 9 leaves them there (outside the repo and DB; `rebuild_all` takes another folder as an argument). Keep them, or re-download from LINZ.
- Access for Claude: SSH key `~/.ssh/id_ed25519_droplet` (read-only use so far); Alex should remove it from `/root/.ssh/authorized_keys` when no longer needed.
- Not used by the old API (kept for the import scripts / later): `trail_tracks_all`, `trail_osm_facilities`.


Step 9 result (2026-12-23): 11 scripts + `rebuild_all` in `etl/trails/` (details in `etl/README.md`). Source files copied to `data/raw/kiwitrail/` (short names); DEM stays in `~/Downloads`. No new dependencies: GeoJSON via Python `json` + COPY + SQL, Shapefile via ogr2ogr, DEM via GDAL command-line tools. A fresh run takes ~1 min (elevation: 1.1 M points in ~35 s). Compared with the step 8 copy (Droplet data): every row and value the same, except ids that restart at 1 (routes now in track order; gazetteer, OSM, regions had offsets from earlier loads; nothing outside the DB uses them, but **step 13's golden master must ignore route ids**), cleaner gazetteer text (no pandas `.0`), filled `shape_length`, corrected `area` of 5 DEM tiles, and 35 route profiles that came from an older run (now equal to the 3D lines; all 1,107,235 heights identical). `meta_data_sources` has 9 KiwiTrail rows (NIWA licence still to confirm). The Playwright scraper, fuzzy name matcher and DOC sitemap matcher were not ported: their result is kept as `etl/trails/niwa_weather_stations.csv`. Improvement idea: nearest weather station by metres instead of degrees (changes ~1 place in 10).

Step 10 result (2026-12-23): `app/trails/` (router, repository, schemas), 6 GET endpoints, 10 tests. Compared with the live old API (api.kiwitrail.com, 81 tracks incl. every track with a known data difference, all regions, the tile map; ~260 polite GET requests): track details, 3D lines (one within 10⁻⁹° float noise), tile map identical; routes identical apart from route ids and the 17 tracks whose old profiles came from an older run (step 9); regions identical apart from `shape_length` (null in the old data). The old backend's venv on the Mac is broken (built for Python 3.14), so the comparison used the live API. Not in the old API and not added: hut/campsite detail endpoints (they come through search, step 11). Weather: each place's `weather_url` (track detail now; huts, campsites and stations in step 11's search results).

Step 11 result (2026-12-23): redesigned instead of copying the old search (RapidFuzz WRatio over all 54,647 names, POST, 10 extra queries per search). Migration `008_trail_search.sql`: `pg_trgm` + `unaccent`, `trail_normalize_name()` (lower case, no macrons or apostrophes, "Mt" → "mount", "Pt" → "point"; used by the table's generated `search_name` and by every query) and `trail_search_index` (49,709 rows: 16 regions, 67 districts, 2,159 suburbs, 1,349 tracks, 929 huts, 312 campsites, 44,877 LINZ names; built in ~4 s, step 12/12 of `rebuild_all`). Ranking: a word starts with the text → weight (region 100 … stream 20) → whole name starts with it → distance in ~100 km steps → shorter name; typos (pg_trgm word similarity ≥ 0.6) only fill what is left, from 3 characters. 0.3–2 ms per search. `/items` counts a track as in the area when its line is (not only its marker). 37 new tests (160 in all). Not done (later): hut and campsite detail endpoints (step 10 said they would come "through search": `/items` has name, region, point and thumbnail, but no `weather_url` or facilities yet), weather stations in search, map markers for the whole view (with the clustering work), the "More filters" (grade, time, dogs, wheelchair).

Step 11 follow-up (2026-12-24): typo search with **edit distance**. "rutorua" found nothing: one wrong letter early in a short word changes 3 of its 8 trigrams (score 0.5 < 0.6). Migration `009_trail_search_edit_distance.sql` turns on `fuzzystrmatch`; the typo query now collects candidates with trigrams at 0.4 (index) and ranks them by Levenshtein distance per typed word (against the start of the closest word in the name), then weight, shorter name, nearest. "rutorua"/"rotarua" → Rotorua, "tongariro crosing" → the Crossing; 1–2 ms. 5 new tests (165 in all).

Campsite dogs fix (2026-12-25): DOC's `dogsAllowed` is a sentence ("No dogs. …", "Dogs on a leash only. …"), so the old yes/no import made all 312 campsites "no dogs". Migration `010_campsite_dogs.sql` replaces `dogs_allowed` with `dogs` (none / leash / permit / allowed, by `trail_dogs_category()`) and `dogs_note` (DOC's whole text, for the detail card); `import_campsites` warns about a sentence it does not know. Result: 223 none, 43 leash, 30 permit, 5 allowed, 11 NULL (empty or "Not Applicable"). Campsite `free` stays unusable: empty in DOC's file. Not in the API yet (comes with the filter params). 12 new tests (177 in all). The Droplet still has the old column: run the migration + `rebuild_all` there at deploy time.

Step 12a result (2026-12-27): Sign in with Google, shared by every app on this API. Migration `014_user_accounts.sql`: `user_accounts` (key: Google's `sub`, never the email) and `user_sessions` (SHA-256 of the cookie token, `app`, `expires_at`; sign out = delete the row). `app/auth/`: `google.py` (google-auth checks signature, iss, aud = one of `settings.google_client_ids` (one client ID per app, `{"kiwitrail": "..."}`), exp, and a verified email), `sessions.py` (cookie `nzdata_session`: httpOnly, Secure, SameSite=Lax, Path=/api, 30 days; dependencies `OptionalUser` / `CurrentUser` for later endpoints), `router.py` (`POST /api/auth/google`, `GET /api/auth/me` (null when signed out), `POST /api/auth/logout`, `DELETE /api/auth/me`). `/api/auth/*` answers are `no-store`; CORS allows credentials + POST/DELETE. New package `google-auth==2.63.7` (brings `cryptography`). 23 tests: 11 with real RSA signatures from a fake "Google" key (forged payload, other signer, wrong aud/iss, expired, unverified email), 12 for the endpoints (cookie flags, hash only in the DB, sign out, stolen cookie after sign out, expiry, delete account, no-store, form POST refused). Frontend (`kiwitrail-frontend`): `src/auth/` (Google's script, `AuthProvider` + `useAuth`), `AccountButton` at the right of the green header (Google's round G button / photo + menu with Sign out). **To switch it on, Alex:** create the OAuth client ID (Web application; origins `http://localhost:5174` + the live domain later), put it in `kiwitrail-frontend/.env.local` (`VITE_GOOGLE_CLIENT_ID`) and `nz-data-backend/.env` (`GOOGLE_CLIENT_IDS`). Deploy note (step 15/16): serve the app and the API under one domain (`kiwitrail.xx` + `api.kiwitrail.xx`), or browsers treat the cookie as third-party and may block it.

Step 12b-1 result (2026-12-28): stable item keys, so user data survives `rebuild_all` (which gives new ids). Key = DOC link id for a track (the walk layer has no asset id; OBJECTID is only a row number), `asset_id` for a hut or campsite. Migration `015_trail_item_keys.sql`: keys required + unique (tracks: CHECK + unique index on `trail_doc_link_id(source_page_url)`, replacing 012's plain index; huts/campsites: `asset_id` NOT NULL UNIQUE), so a bad import fails and keeps the old rows; function `trail_item_key(type, source_page_url, asset_id)`. API: `key` on items, markers and the detail. `rebuild_all` now lists items whose key disappeared (their user data stops showing). 2,590 keys (1,349 tracks, 929 huts, 312 campsites). Tests: every key present and unique, the database refuses 4 kinds of broken key, `lost_keys`, key in the API = key in the database. User tables (12b-2..4) will point to (item_type, item_key), with no foreign key to the trail tables.

Step 12b-2 result (2026-12-28): "save" and "completed" marks, private to each user. Migration `016_user_item_marks.sql`: `user_item_marks` (user_id → `user_accounts` ON DELETE CASCADE, item_type, item_key (CHECK: a link id or an asset id), mark `save`|`completed`, created_at; PK on all four, so a mark is on or off), index (item_type, item_key, mark) for the counts of 12b-5. No foreign key to the trail_* tables: a rebuild can't delete marks; a mark on a removed item is kept but not listed. New module `app/marks/`: `GET /api/trails/marks` (my marks, newest first, with each item's id + name today), `PUT` / `DELETE /api/trails/marks/{type}/{key}/{mark}` (idempotent; PUT 404 for an unknown key, 422 for a bad one; DELETE also works for a removed item). All need sign-in (401) and are `no-store`; CORS now allows PUT. 13 tests (sign-in needed, idempotent, save ≠ completed, every type, users see only their own, bad/unknown keys, removed item, account deletion, no-store; a mutation check without the user filter fails 11 of them). Frontend (2026-12-28, `kiwitrail-frontend`): `src/marks/` (`MarksProvider`, keyed by user id so sign-out drops the marks; loads `GET /api/trails/marks` once into a Set of `type:key:mark`; optimistic: `wanted` vs `onServer` sets, one request at a time per mark until they agree, so fast clicks can't arrive out of order; refused → icon goes back + "Couldn't save" note), `components/MarkButton` (bookmark / tick, filled green when on, `aria-pressed`; signed out → "Sign in to save" note). The result card is now a `<div>` with a stretched select button (the name), because a button can't hold the mark buttons. Also on the detail page. `key` added to the frontend item types. Not built: a date for "completed" (add later if wanted).

Step 12b-3 result (2026-12-29): likes (the heart, Twitter-style), with a public count. Migration `017_user_item_likes.sql`: `like` is a third mark in `user_item_marks` (same on/off rules and endpoints as save/completed). New `GET /api/trails/counts?items=type:key&...` (1-100 items, no sign-in, `no-store`): likes per item, in the order asked, 0 for none. A separate request on purpose: `/api/trails/items` is cached for an hour, likes change all the time. 10 new tests (345 in all). Frontend: `src/marks/CountsProvider` (outside `MarksProvider`: everyone sees counts; asks for each item once, then my likes change the number at once, and back if the server refuses), `MarkButton` does likes too (pink filled heart + number; space kept for 2 digits so the icons line up). ResultPanel and ItemDetail ask for their items' counts. Tested in the browser (1 → 2 → 1, card and detail agree; test data removed).

Step 12b-4 result (2026-12-29): comments, in an Overview | Comments tab of the detail page, no replies (decided 2026-12-29). Migration `018_user_comments.sql`: `user_comments` (id, user_id → `user_accounts` ON DELETE CASCADE, item_type, item_key, body CHECK 1-1000 characters, created_at, edited_at); indexes (item_type, item_key, id DESC) for pages + counts, (user_id, created_at) for the spam limit. New module `app/comments/`: `GET /api/trails/comments/{type}/{key}?before=&limit=` (public, newest first, id cursor, `mine` per comment), `POST` (sign-in, 404 unknown item, 429 after 5 a minute), `PATCH` / `DELETE /api/trails/comments/{id}` (author only: 403). Text tidied (line ends, trim, max one empty line). Author = name + photo, never email. `no-store`; CORS allows PATCH. `GET /api/trails/counts` now also returns `comments`. The key checks moved to `app/trails/item_keys.py` (shared by marks and comments). 21 new tests (366 in all; a mutation check without the author rule fails). Frontend: `CommentButton` (💬 + number) on cards (opens the item on its Comments tab, scrolled to the tabs) and the detail page; `ItemDetail` tabs (role=tablist); `CommentsTab` (form with counter near the limit, a failed post keeps the text; list with avatar or first letter, "2 h" times with the full date on hover, "· edited", Edit / Delete with an inline confirm, long comments cut after 6 lines with Show more, plain text with `pre-line`; Show more comments, 10 at a time; signed out: "Sign in to write a comment"). Icon slots widened to 48 px for 2-digit numbers. Tested in the browser with a test user's 11 comments (test data removed).

### KiwiTrail filters: design (decided 2026-12-25)
The filter panel in `kiwitrail-frontend` (layout done by Claude 2026-12-25; Alex sends the choices as query params). **Backend built 2026-12-27** (see "Built" at the end of this section).

**Filters and their data** (checked against `nzgeo` on 2026-12-25)
| Filter | Column | State |
|---|---|---|
| Show (track / hut / campsite) | `trail_search_index.type` | works today (`types`) |
| Track grade | `trail_tracks.difficulty` (1,347 of 1,349; can hold several: "Easy, Advanced") | needs an `/items` param; match if **any** grade is picked |
| Time | `trail_tracks.completion_time`, free text (1,299 of 1,349; 281 patterns, ~97% simple) | needs min/max in the ETL (below) |
| Length | `trail_track_route.length_m` (1,345 of 1,349 tracks; up to 36 routes per track) | needs min/max in the ETL (below) |
| Huts: bookable | `trail_huts.bookable` ('Yes' 156 / 'No' 773) | needs a param |
| Campsite type | `trail_campsites.campsite_category` (Great Walk, Serviced, Standard, Basic, Backcountry) | needs a param |
| Campsite bookable | `trail_campsites.bookable` (215 of 312) | available, not in the panel yet |
| Campsite dogs | `trail_campsites.dogs` (none / leash / permit / allowed) | fixed 2026-12-25 (above); needs a param |
| Campsite free | `trail_campsites.free` | **dropped**: empty in DOC's file |

**Rules**
- Within a section the choices mean OR (Easy or Intermediate); between sections, AND (Easy and under 3 hr).
- **Search picks *where*, filters pick *what*** (Alex, 2026-12-25). The search box only decides where the map flies; it never changes or clears the filters. The filters decide what is shown, in the result list **and** on the map (markers).
- The search dropdown is never filtered: typing a name always finds it, even when its type is off.
- The picked item is always shown (detail card + highlighted on the map), even if the filters would hide it; the filters apply to the other items.
- Filters are cleared only by the user ("Clear all" or ✕ on a label). An empty list says "No results with your filters" with a "Clear filters" button.

**Time and length: a min and a max, not one number** (Alex's decision)
- Problem: many tracks are a network of short walks (Urupukapuka Island Walk: 36 routes, 11.6 km in all, the longest 2 km). A family walks 1–2 of them; a single total would hide the track from them for ever.
- Each track gets `min`/`max` for length and for time. A filter **matches when the ranges overlap** (`track_min < filter_max AND track_max >= filter_min`): "Under 5 km" asks "can I do a walk under 5 km here?", not "is the whole track under 5 km?". The same idea as grade ("any part fits").
- Users see the range ("0.8–11.6 km", "20 min – 2 hr") on the card; the detail panel shows each route and DOC's own time text, so they can check which part suits them.
- Details to settle when building:
  1. Length min = the shortest route, but **ignore tiny connectors** (e.g. under ~300 m), or a long track claims a walk nobody does. Max = the sum of the routes.
  2. Time "one way": keep DOC's number as written; show "one way" in the detail panel (don't double it).
  3. Text that can't be read (~3%, e.g. "Nov-Apr: 7-8 hr | May-Oct: 9 hr"): min/max stay NULL, so the track shows only when no time filter is on; the detail panel still shows DOC's text.

**Built (2026-12-27)**
- Migration `013_trail_track_ranges.sql`: `trail_tracks.time_min_minutes / time_max_minutes / length_min_m / length_max_m`, filled by `etl/trails/build_track_ranges.py` (a `rebuild_all` step). Time read for 1,274 of 1,299 texts (98.1%; `--unread` lists the rest); length for all 1,349 tracks (min = shortest route of at least 300 m, max = the sum).
- `/items` and `/markers` take the same params (one FastAPI dependency `item_filters` → `ItemFilters`; one SQL builder `repository.filters_sql`, added after the area in the list, the count and the markers, so the map count always equals the list total): `grade` (repeat), `time_min_minutes`, `time_max_minutes`, `length_min_km`, `length_max_km`, `hut_bookable`, `campsite_category` (repeat). Unknown values or min ≥ max → 422. Only filters that are on add SQL.
- Each kind's SQL is wrapped in `s.type <> 'track' OR (…)`, so a track filter never hides a hut or a campsite. A filter max is not included ("Under 1 hr" = < 60 min).
- All NZ, examples: no filter 2,586 · Easiest 1,454 (213 tracks) · Under 1 hr 1,575 (334 tracks) · Bookable huts 1,813 (156 huts) · Great Walk campsites 2,326 (52).
- Not yet: campsite dogs and bookable params (not in the panel); the range on the result cards (frontend); "the picked item is always shown" is the frontend's job (it keeps the selected item).

### KiwiTrail map facilities: design (planned 2026-12-26, build later)
**Built 2026-12-29.** `GET /api/trails/facilities?bbox=…&types=…` (`list_facilities`, `facilities_in_bbox`; named ones first, limit 1,000; 8 tests in `tests/trails/test_facilities_api.py`, 374 in all). **Change from the design: peaks are included** (Alex asked for "places and facilities"), as grey "place" markers with their height in the hover text. Frontend `FacilityMarkers` (22 px, `zIndexOffset -1000`, 300 ms wait, whole map bbox, nothing below zoom 13).
Alex's idea: **at zoom 13 and closer, show facilities (toilets, parking, ...) on the map.** Recorded only: build when Alex asks. It needs a backend step first, so it waits for Alex to name it.

**Data (already loaded, step 8):** `trail_osm_facilities` (OpenStreetMap points, `facility_type`, `name`, `geom`): toilet 2,946 · parking 2,606 · viewpoint 2,023 · drinking_water 1,445 · picnic_site 475 · shelter 409 · peak 12,517. No endpoint reads it yet.

**Backend:** `GET /api/trails/facilities?bbox=…&types=toilet&types=parking`
- Returns only what a marker needs: `id, type, name, lat, lng`. No pages (a zoom-13 view is ~30 × 20 km), but a safety limit (e.g. 1,000) for a huge bbox.
- **Peaks left out** (places, not facilities; 12.5k of them).
- pytest tests like the other endpoints.

**Frontend:** a `FacilityMarkers` layer inside MapContainer
- Zoom ≥ 13: load the facilities for the view (same pattern as the result list: `moveend`, 300 ms wait, `AbortController`). Below 13: draw nothing, no request.
- Small plum circles (`MarkerIcon kind="facility"`, ~22 px), the same icons as the Map key, drawn **under** the track/hut/campsite markers. Hover shows the name ("Toilet", "Whakapapa car park").
- Context only: not selectable, not in the result list.
- Area = the whole map (not only the part right of the side column).
- Check plum (`#9a3f86`) next to the magenta selection colour (`#d6247a`); adjust one if too close.

### KiwiTrail: photos from DOC pages (checked 2026-12-26, build later)
Alex's idea: collect the photos on each item's DOC page for the detail page. Recorded only: build when Alex asks.

**Found (7 sample pages):** most pages have only the large hero photo (the same picture as our thumbnail, up to 1920 px); some have none; extra photos are rare (Tongariro Alpine Crossing: 2, both "Image: Zhi Yuen Yap ©").

**DOC's rules** (doc.govt.nz/footer-links/copyright): site material is Crown copyright, CC BY 4.0 unless it says otherwise; credit "Source: Department of Conservation". Photos follow their caption: "DOC" = reuse with credit; "Creative Commons" = that licence; "©" = **no reuse without the owner's permission**. robots.txt allows the item pages (blocks /images/, /api/).

**Plan:** table `trail_item_photos` (item type + id, order, url, alt, credit, licence doc/cc/third_party/none); ETL `fetch_doc_photos` (2,590 pages, 1 request/s, generic user agent, raw pages saved under `data/raw/` so re-runs don't ask DOC again); the detail APIs return only reusable photos with their credit (© ones stored, never sent); the detail page shows the hero, a small gallery and credit lines.
**Import plan (2026-12-26, Alex wants all page info, not only photos; the frontend template `DocDetailView` + type `DocDetail` show the target shape):**
1. ✅ `etl/trails/fetch_doc_pages.py`: raw pages → `data/raw/doc_pages/<link id>.html.gz` (built 2026-12-26).
2. ✅ `parse_doc_pages.py` (+ `html_tree.py`): pages → `data/processed/doc_pages.jsonl` (Pydantic `DocPage`; 19 unit tests on a made-up page in DOC's structure). Built 2026-12-26.
   **Found on 835 track pages:** name/intro/facts/sections/contact ~100%; hero photo 79%; more than 1 photo 28% (galleries are `<doc-image-carousel>`, missed by the first check); related items 20%; highlights almost never (1 page); notices only on some campsites.
   **Photo licences** (1,300+ photos): doc 434, © 320, CC BY-NC 4.0 227, other CC (incl. NC, ND, SA) ~290, unknown 41. Corrections: the McIntosh Hut hero is Ben Naley, CC BY-NC (not DOC); "Name | DOC" captions are DOC photos by a named photographer (credit "Name / DOC").
   **Alerts are not in the HTML:** `<doc-alerts guid>` is filled by DOC's JavaScript from `/api/` (blocked in robots.txt). We store the guid only; the page links to DOC for live alerts.
   **Sections are richer than the template's DocSection:** each is a list of blocks (heading, subheading, paragraph, list, link). The frontend type changes in step 5.
3. ✅ Migration `011_trail_doc_pages.sql` + `etl/trails/load_doc_pages.py` (built 2026-12-26). **Changed from the plan:** keyed by DOC's **link id**, not item type + id: 10 huts share one page, and `rebuild_all` gives items new ids while the link id stays. Join: `trail_doc_link_id(source_page_url) = link_id` (an inlined SQL function: two primary-key lookups, 0.13 ms). Tables `trail_doc_pages` (JSONB: key_facts, highlights, notices, sections, related, contact) and `trail_doc_photos` (link_id, position; CHECK on the licence codes). Tests: the SQL and Python link-id rules agree on every URL; ≥98% of items have a page; photo positions 0..n-1.
   **Found:** the link shared by 10 East Coast huts (Makakoere, Te Pua, ...) is DOC's "Te Urewera hut removals" page: those huts may be gone. Check before showing them (record only).
   **Full load (2026-12-26):** 2,574 pages (1,345 tracks, 918 huts, 310 campsites, 1 other), 0 parse failures; tracks 1,345/1,349, huts 928/929, campsites 310/312 have their page. 4,056 photos: shown ~2,760 (68%); © 1,173 and unknown 120 never sent. 26% of pages have more than one photo.
   **Raw HTML** in `data/raw/doc_pages/` (~35 MB, 2,581 files) and the JSONL: **keep until Alex says to delete them.**
4. ✅ `GET /api/trails/items/{type}/{id}` → `ItemDetail` (built 2026-12-26): our item (name, region and point from the search index, like the list) + `doc` (null when there's no page, or the page is about something else, e.g. the hut-removals page). Photos: only `doc`, `cc0` and CC BY*; NC only while `settings.show_non_commercial_photos` (default true; one switch if KiwiTrail ever earns money); © and unknown never sent; `may_crop: false` for ND; `display_url` = DOC's 919 px copy (`/thumbs/hero/...`, ~100 KB). Related items get our `item_type` + `item_id` when we have that page, so the app can open them. ~3 ms per request.
   Migration `012_trail_doc_link_indexes.sql`: expression indexes on `trail_doc_link_id(source_page_url)` (3 item tables) and `rtrim(url, '/')`: the related lookup went from 270 ms to 0.4 ms.
5. ✅ Frontend (built 2026-12-27): `useItemDetail` loads `/api/trails/items/{type}/{id}`; `ItemDetail` (Back, photo carousel, header, loading / failed / no-page states) + `DocDetailView` (a "check alerts and closures on DOC" line, notices, key facts with the grade sign, highlights, intro, "Book on DOC", open/close sections, related items, visitor centre, attribution + copied date). Related items we have open in the app; a related hut or campsite also flies the map there once its point loads. Photo credit line: "Photo: name · licence" (licence linked); ND photos uncropped. `/detail-template` now shows real API data (4 examples); the old sample data was removed.
   **Done 2026-12-29 (migration 022):** cards, markers and the detail `thumbnail_url` show DOC's thumbnail only when the page's hero photo may be shown (`trail_photo_may_show()`, one rule shared with the detail photos; NC follows `show_non_commercial_photos`); else the Commons photo, else null. Result: 2,355 DOC thumbnails → 1,441 kept, 310 replaced by Commons, 604 now no photo (673 © / unknown heroes + 241 pages with no parsed photo to check). 3 tests in `tests/trails/test_external_photos.py`. **Then migration 023:** when the hero can't be shown, the card uses the page's first photo we may show (not ND), as DOC's small copy `/thumbs/large/{contentassets|globalassets}/...` (~10 KB), before the Commons photo. Cards with a photo: 1,827 → 1,956 of 2,590 (any photo at all: 1,959). *Was:* result cards and markers still show DOC's `thumbnail_url` (`/thumbs/large/link/...`), which is the page's hero photo. 589 heroes are © and 88 unknown (~32%), so cards show photos the detail page hides. Fix: `/items` and `/markers` return `thumbnail_url = null` when the hero's licence isn't allowed (join `trail_doc_photos` position 0).

**To decide in step 4 (which photos the API sends):** `doc` and CC BY / BY-SA: yes, with credit. `copyright`: never. `unknown` (no licence in the caption): recommend no (safe default). CC **NC** (non-commercial): fine while KiwiTrail is a free portfolio app; must go if it ever earns money. CC **ND** (no derivatives): showing the photo is fine, but cropping it with object-fit: cover may count as a change; show ND photos uncropped (contain), or skip them.
