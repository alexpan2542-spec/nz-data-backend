# nz-i-am-new-here: Project Plan

(Working title of the first app: "Where should I live?" Explorer.)

A map app that helps **new international families in NZ** choose where to rent:
typical rent by area, schools, school zones, and (later) bus routes and services nearby.

Part of Alex's NZ geo-data showcase (with KiwiTrail and others).

---

## ▶️ Resume here (updated 2026-12-20, end of session)

### Next step
**Alex builds the frontend alone, step by step, with Alex's own design.** Claude helps only
when Alex asks (explain, review, debug), and does not write frontend code unprompted.
`frontend/` is an empty Vite + React + TypeScript project. Claude's earlier version (map, API
client, hooks, panel stubs) is on branch `frontend-claude-version`, for reference only.

### Current state
| Part | State |
|---|---|
| Database | Schema `newhere` in the local `postgres` DB (shared with KiwiTrail's tables in `public`). Tables: `schools` (2,576, all NZ; 60 in Hamilton City), `school_zones` (1,330), `sa2_areas` (2,239, SA2 **2019**), `rents` (65,231 rows, 2024 Q4 → 2026 Q3), `data_sources`, `schema_migrations`. Changes = new file in `db/migrations/` + `db/migrate.py` |
| Data import | `etl/` scripts for schools, zones, SA2, rents (run order and sources: `etl/README.md`). Raw files in `data/raw/` (not in git) |
| Backend | FastAPI in `backend/`. **All 13 endpoints exist** (list: `docs/backend-design.md` §3, or `/docs`). Real data: schools, zones, areas/rent, location summary, sources. **SAMPLE data** (`"sample": true`): transport stops/routes, places, place categories, address search. 36 pytest tests, ruff |
| Frontend | Empty Vite React TS app: Alex's work |
| Design doc | `docs/backend-design.md` (approved): tables, endpoints, phases A–E |

### How to run
```bash
cd ~/Projects/nz-i-am-new-here/backend && .venv/bin/uvicorn app.main:app --reload   # :8000, /docs
cd ~/Projects/nz-i-am-new-here/frontend && npm run dev                              # :5173
```
CORS already allows `http://localhost:5173`. Alex often runs the backend from PyCharm: use
**Run**, not Debug, with `--reload` (Debug + `--reload` crashes; see the session notes).

### Open items
1. **Git:** PR #1 (`feature/db-schema`) is still open. Everything since is committed locally on
   `feature/frontend-setup` (includes the backend commits), **not pushed**. To do:
   `gh pr merge 1 --squash --delete-branch`, then push `feature/frontend-setup` and open one PR.
2. **Phase C (buses):** needs the Busit GTFS source URL + licence. transit.land feed
   `f-busit~nz` blocks automated tools: Alex checks it in a browser. Newest version seen in
   search results ended 2026-10-25 (may be stale).
3. **Phase D (ECE centres):** same data.govt.nz page as the schools CSV ("Early Childhood
   Services (ECEs) Directory [.csv]"). **Phase E (addresses):** LINZ NZ Addresses (free account).
4. Zone licence: confirm on the Education Counts page (assumed CC BY 4.0).
5. Later: move off the `postgres` maintenance DB to a named DB before deploying; GitHub repo
   stays private until Slice 1 + README are ready.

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

## Restructure plan: one backend + several frontends (planned 2026-12-23)

Goal:

| Repo (GitHub) | What's in it | Deployed to |
|---|---|---|
| `nz-data-backend` (new) | FastAPI backend for **all** apps + `db/migrations` + `etl/` | DigitalOcean Droplet (Docker Compose + Nginx) |
| `nz-schools-suburbs` (new) | Portal page at `/` + the Schools & Suburbs app at `/schools-suburbs` | Vercel |
| `kiwitrail` (existing) | KiwiTrail frontend only (its backend moves into `nz-data-backend`) | Vercel (`kiwitrail.vercel.app`, unchanged) |
| `nz-i-am-new-here` (existing) | This prototype: kept as a private reference, then archived | — |

The current code is a prototype; Alex recodes it in the new repos. GitHub actions (creating, renaming, archiving repos) only when Alex asks at the time.

### Phase 1: finish the prototype (now)
1. Rename the app in the UI to **NZ Schools & Suburbs** (page title, heading, portal card); hide the unused toggles ("Buses", "More").
2. Write down what the prototype taught: the final table list, API endpoints and screens (this file + `docs/`).
3. Decide the **finished tables**: the ones the live app reads. Import-only tables (`sa1_areas`, raw census tables, …) never go to the server.

### Phase 2: the backend repo `nz-data-backend` (local first)
Claude builds it; **one step at a time, only when Alex says which step** (decided 2026-12-23). Folder: `~/Projects/nz-data-backend`. Raw data files are not copied: `DATA_DIR` points to this repo's `data/`.

| Step | What | Done when |
|---|---|---|
| 1 ✅ | Skeleton: `pyproject.toml`, venv, `app/core/` (config, SQLAlchemy engine + `get_db`), `main.py` with `/api/health`, `.env.example`; create DB `nzgeo` + PostGIS | `pytest` passes, `/api/health` says the DB is reachable |
| 2 ✅ | `db/migrate.py` + fresh migrations `001_meta` … `006_school_facts` with the new table names (below) | `\dt` in `nzgeo` shows every table |
| 3 ✅ | ETL: areas + census (`etl/areas/`, `etl/census/`) | row counts match the prototype |
| 4 ✅ | ETL: rent + schools + school facts (`etl/rent/`, `etl/schools/`, the `build_*` scripts) | row counts and spot checks match |
| 5 ✅ | `schools/` module (list by bbox, detail, zones, dashboard) + tests | answers match the prototype API |
| 6 ✅ | `areas/` (map + suburb panel at `/api/areas/{id}`) + `search/` + tests | answers match the prototype API |
| 7 ✅ | Point the prototype frontend at the new API; check every screen | no visible difference |
| 8 | `Dockerfile`, `docker-compose.yml` (API + PostGIS), GitHub Actions (ruff + pytest), README | `docker compose up` works on the Mac |

Dropped in the rebuild (not used by the frontend): addresses, location, transport, places, `zones/at`, sources. `/api/areas/{id}/rent` becomes `/api/areas/{id}`.

The prototype's `newhere` schema was dropped on 2026-12-23 (Alex's request). Backup: `~/Projects/archive/newhere-2026-12-23.dump` (restore one table with `pg_restore -d postgres -n newhere -t <table> …`). Prototype row counts, to check steps 3–4 against:

| Prototype table | Rows | | Prototype table | Rows |
|---|---|---|---|---|
| schools | 2,576 | | areas | 2,226 (2,159 suburbs + 67 districts) |
| school_zones | 1,330 | | sa2_areas | 2,239 |
| school_rolls | 43,194 | | area_sa2 | 2,159 |
| school_roll_year_levels | 317,277 | | sa1_areas | 33,148 |
| school_years_taught | 2,497 | | census_sa1_profile / census_sa1_ages | 33,164 each |
| school_zone_population | 2,466 | | suburb_census_profile | 2,159 |
| school_rent_areas | 47,087 | | rents | 65,231 |
| school_rent_premium | 1,243 | | ero_reviews / ero_judgements | 6,889 / 2,835 |
| ncea_eqi_group | 63 | | | |

Table names (all in `public`):

| New | Prototype (`newhere`) | Live server? |
|---|---|---|
| `school_directory` | `schools` | ✅ |
| `school_zones`, `school_rolls`, `school_roll_year_levels`, `school_years_taught`, `school_zone_population`, `school_rent_areas`, `school_rent_premium` | same names | ✅ |
| `school_ero_reviews`, `school_ero_judgements` | `ero_reviews`, `ero_judgements` | ✅ |
| `school_ncea_by_eqi_group`, `school_eqi_group_ranges` | `ncea_eqi_group`, `eqi_group_ranges` | ✅ |
| `area_boundaries` (suburbs + districts) | `areas` | ✅ |
| `area_sa2`, `area_suburb_sa2` | `sa2_areas`, `area_sa2` | ✅ |
| `area_sa1` | `sa1_areas` | ❌ import only |
| `census_suburb_profile` | `suburb_census_profile` | ✅ |
| `census_sa1_profile`, `census_sa1_ages` | same names | ❌ import only |
| `rent_bonds` | `rents` | ✅ |
| `meta_data_sources`, `meta_migrations` | `data_sources`, `schema_migrations` | ✅ |

### Phase 3: the frontend repo `nz-schools-suburbs`
1. New Vite + React + TS project; recode the screens from the prototype.
2. Routes: portal at `/`, the app at `/schools-suburbs` (lazy-loaded). `vercel.json` rewrites to `index.html`.
3. API address from an env variable (`VITE_API_URL`): local = `http://localhost:8000`, live = the Droplet's `api.` address.
4. GitHub Actions: build + oxlint on every push; Vercel deploys from `main` and makes preview deploys for pull requests.
5. API changes found in step 7 (2026-12-23) that the recoded screens must use:
   - The suburb panel is `GET /api/areas/{id}` (was `/api/areas/{id}/rent`); same JSON.
   - The local API runs on port **8001** (`vite.config.ts` proxy, or `VITE_API_URL`).
   - The dashboard no longer sends `demand` (or its `compared_with`, `degree_percent`, `no_qualification_percent`); no screen used them, so drop them from `types/dashboard.ts`.

### Phase 4: go live on the Droplet (beside the current KiwiTrail backend)
1. Check the Droplet's RAM and disk: PostGIS + two APIs need about **2 GB RAM**; add swap or resize if needed.
2. Create the `nzgeo` DB on the server; copy only the finished tables (`pg_dump -t …` locally → `pg_restore` on the server).
3. Add the new API container; Nginx sends `api.<domain>` to it, with HTTPS (Let's Encrypt). The old KiwiTrail backend keeps running unchanged.
4. CORS allows only the frontends' addresses (the Vercel domains + localhost).
5. Nightly `pg_dump` backup (later: copy it to S3 as the first AWS step).

### Phase 5: move KiwiTrail into the shared backend (later)
KiwiTrail is **live** and has **user data** (comments, favourites, home visits, uploaded images, Google sign-in), so it moves without downtime:
1. Port its API into `app/trails/` with the prefix `/api/trails/…` (SQLAlchemy, like the rest). Port its tests too.
2. New migration: rename its tables `kiwi_*` → `trail_*` in `nzgeo`. Copy the user tables from the **live** server DB, not from the Mac.
3. Move the uploaded images to a Docker volume on the Droplet (later S3); move the Google sign-in settings into the shared config.
4. Run old and new backends side by side; point the KiwiTrail frontend's `VITE_API_URL` at the new API; check every feature; then stop the old backend container.
5. Remove `backend/` from the `kiwitrail` repo and update its README to link to `nz-data-backend`.

### Phase 6: tidy up
1. READMEs: the backend lists every app it serves and links each frontend; each frontend links the API and its live demo.
2. Archive the `nz-i-am-new-here` repo (read-only) once the new app is live.
3. Update the portal page and LinkedIn/CV links.

### DB layer (decided 2026-12-23)
- **SQLAlchemy 2.0** for the shared backend: engine + pool, ORM for simple CRUD (comments, favourites), plain SQL through `text()` for the heavy PostGIS queries. See interview question #33.

---

## Slices

| # | Feature | Data | API (draft) | Status |
|---|---|---|---|---|
| 1 | School dots on a map, with details | MoE Schools Directory | `GET /api/schools?bbox=minLng,minLat,maxLng,maxLat` → GeoJSON | ⏳ designing |
| 2 | Click the map → "You are in zone for: …" | MoE school enrolment zones | `GET /api/zones/at?lat=..&lng=..` | |
| 3 | Typical rent panel | MBIE rental bond data + Stats NZ SA2 **2019** boundaries | `GET /api/rents?sa2=..&bedrooms=3` | |
| 4 | Bus stops and routes near schools | Regional GTFS (Hamilton: to check) | | |
| later | ECE centres, supermarkets, libraries, parks, GP clinics | MoE ECE directory, OpenStreetMap (ODbL: check share-alike), … | | |

---

## Data sources (checked 2026-12-19)

| Data | Source | Format | Watch out for |
|---|---|---|---|
| Schools | [MoE Schools Directory on data.govt.nz](https://catalogue.data.govt.nz/dataset/directory-of-educational-institutions) ("Schools Directory [.csv]"; [API](https://www.educationcounts.govt.nz/directories/school-directory-api)) | CSV with latitude/longitude, updated nightly; SQL API on data.govt.nz | CC BY 4.0. File name has a date, so the download URL changes: link to the dataset page, not the file. Closures: separate "School mergers, closures and new schools" XLSX on the same page |
| School zones | [MoE enrolment zones](https://www.educationcounts.govt.nz/data-services/school-enrolment-zones): `Enrolmentschememaster.zip` (blocks automated downloads: use a browser). Don't use the Eagle ArcGIS copy (generalised, "topicality 2018") | MapInfo TAB, NZTM, updated each school term | Boundaries are **approximate**; may be out of date (check the date). Not every school has a zone |
| Rent | [MBIE rental bond data](https://www.tenancy.govt.nz/about-tenancy-services/data-and-statistics/rental-bond-data/), [Market Rent API](https://portal.api.business.govt.nz/api/market-rent) | Quarterly CSV (~12 MB) or API (JSON/CSV, free key) | Medians of **new bonds**, not listings. Uses **SA2 2019** codes. 1-bedroom data: small samples |
| Area boundaries | Stats NZ Datafinder: SA2 **2019** | Shapefile / GeoJSON | Must be the 2019 version to match the rent codes |

Licences: most NZ government data is CC BY 4.0. Check each download page, and add a
"Data sources" section to the app.

### Product rules (from the data limits)
- **Zones:** always show "Zone boundaries are approximate. Confirm the address with the school." plus a link to the school.
- **Schools without a zone:** show as "No zone: open enrolment".
- **Rent:** say "typical rent for new tenancies", and link to Trade Me Property for real listings (no scraping).
- **Visa / domestic-student rules for children:** never write rules in the app; link to official MoE and Immigration NZ pages.

---

## Slice 1: Draft schema (to review)

Column names are a guess: **check them against the real Schools Directory CSV**.

```sql
CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE schools (
    id                   integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,  -- surrogate key
    moe_number           integer     NOT NULL,    -- MoE institution number (natural key, kept as data)
    status               text        NOT NULL DEFAULT 'open',  -- 'open' / 'closed' (never delete)
    name                 text        NOT NULL,
    school_type          text        NOT NULL,    -- plain text: MoE may add new types
    authority            text,                    -- State, State Integrated, Private
    gender               text,                    -- Co-Ed, Boys, Girls
    eqi                  smallint,                -- Equity Index (null for some schools)
    roll                 integer,                 -- total number of students
    has_enrolment_scheme boolean     NOT NULL DEFAULT false,
    street               text,
    suburb               text,
    city                 text,
    phone                text,
    email                text,
    website              text,
    geom                 geometry(Point, 2193) NOT NULL,   -- NZTM, metres
    source_updated_at    date,                    -- date of the directory file
    imported_at          timestamptz NOT NULL DEFAULT now(),
    closed_at            timestamptz
);

-- Only one open row per MoE number
CREATE UNIQUE INDEX schools_moe_open_uq ON schools (moe_number) WHERE status = 'open';
CREATE INDEX schools_geom_idx ON schools USING GIST (geom);

-- Slice 2 (updated after checking the real file):
CREATE TABLE school_zones (
    id             integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    moe_poly_id    integer NOT NULL,          -- MoE PolyID
    school_id      integer NOT NULL REFERENCES schools(id),
    name           text    NOT NULL,          -- PolyName, includes the year range
    approved_on    date,
    effective_from date,                      -- may be in the future
    geom           geometry(MultiPolygon, 2193) NOT NULL,
    source_version text,                      -- e.g. 'v26112026'
    imported_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX school_zones_geom_idx ON school_zones USING GIST (geom);
```

**Import rule (decided):** load CSV into a staging table → upsert on `moe_number` (open rows)
→ mark open rows missing from the file as closed → all in one transaction. Stop if the file
is empty or much smaller than the last import.

### Schools CSV: what's really in it (checked 2026-12-19)

File: `schooldirectory-19-12-2026-074523.csv`, 2,578 rows, 51 columns, UTF-8 **with BOM**
(read with `encoding="utf-8-sig"`). Column names contain macrons (`Māori`, `Takiwā`).

| Table column | CSV column | Notes |
|---|---|---|
| `moe_number` | `School_Id` | unique in the file |
| `name` | `Org_Name` | |
| `school_type` | `Org_Type` | e.g. Contributing, Full Primary, Secondary (Year 9-15), Intermediate |
| `authority` | `Authority` | `State`, `State : Integrated`, `Private : Fully Registered` |
| `gender` | `CoEd_Status` | `Co-Educational`, `Girls School`, `Boys School` |
| `eqi` | `EQi_Index` | text **"not applicable"** → NULL |
| `roll` / `roll_date` | `Total` / `Roll_Date` | empty for 69 schools |
| `has_enrolment_scheme` | `Enrolment_Scheme` | `Yes`/`No` → boolean. **No zone polygons in this file** (Slice 2 source) |
| `street`, `suburb`, `city` | `Add1_Line1`, `Add1_Suburb`, `Add1_City` | street has a trailing space: trim. Suburb empty for half |
| `phone`, `email`, `website` | `Telephone`, `Email`, `URL` | |
| `sa2_code` (new) | `Statistical_Area_2_Code` | useful for Slice 3 (rent). Check: SA2 2019 or 2023? Rent data uses 2019 |
| `status` | `Status` | only `Open` (2,563) and `Proposed` (15). **Closed schools are not in the file**, so "missing = closed" is the rule |
| `opened_on` (new) | `DateSchoolOpened` | |
| `geom` | `Latitude`, `Longitude` | 2 schools have none (Mt Hobson Academy, Victoria Valley; not in Hamilton): skip and log |

Skip: `Fax`, `Takiwā` (always empty), `Contact1_Name` (a person's name: not needed), postal address
(`Add2_*`), electorates, ethnicity counts.

**Hamilton filter:** `Territorial_Authority = 'Hamilton City'` (60 schools), not `Add1_City` (73,
includes nearby towns' postal names).
**Proposed schools:** import with status `proposed`; the map shows `open` only.

### School zones: what's really in it (checked 2026-12-19)

File: `Enrolmentschememaster.zip` → `ESmaster v26112026.TAB` (MapInfo) + `Readme.txt` (the changes
in this version). Version "as at 26/11/2026"; a new version comes out each school term.
1,330 polygons for 1,295 schools. CRS is NZTM but **unnamed** in the file: set EPSG:2193 explicitly
on import. Geometry type "Unknown" (mixed polygon/multipolygon): convert with `ST_Multi`. Charset
WindowsLatin1 (names may lose macrons: take names from `schools`). Check `ST_IsValid` after import.

| Table column | TAB field | Notes |
|---|---|---|
| `moe_poly_id` (new) | `PolyID` | unique per polygon (natural key of a zone) |
| `school_id` | `SchoolID` → `schools.moe_number` | all 1,295 IDs exist in the directory |
| `name` (new) | `PolyName` | carries the year range, e.g. "Taipa Area School (Year 7-8)" |
| `office` | `Office` | MoE regional office (AK, HM, WN, SI…): skip? |
| `approved_on` | `ApprovalDate` | null for 21 |
| `effective_from` | `EffectiveDate` | **can be in the future** (e.g. 2027-01-01) |
| — | `INSTTYPE` | skip: use `schools.school_type` |

Findings that change the design:
- **One school can have several zones**, by year level (30 schools, e.g. area schools: Year 1-6 / 7-8 / 9-15). Confirms the separate `school_zones` table (one-to-many).
- **Future zones:** some zones start on 2027-01-01. Show "This zone starts on …"; the "you are in zone for" query must check `effective_from`.
- **Zones described in writing only:** 19 schools have `Enrolment_Scheme = Yes` but no polygon (the Readme lists "Written Description only"). Show "Zone described in writing only: check the school website."
- **Hamilton:** 40 of 60 schools have a zone, and every one of them has a polygon. The other 20 have no zone (open enrolment).
- **Re-import each term:** abandoned schemes disappear from the file, so the same "missing = remove" rule applies (keep history or delete: decide when writing the import).
- Licence: not in the Readme. Check the MoE page (probably CC BY 4.0).

Example query (schools within 2 km of a point, input in WGS84):
```sql
SELECT id, name, ST_AsGeoJSON(ST_Transform(geom, 4326)) AS geojson
FROM schools
WHERE ST_DWithin(geom, ST_Transform(ST_SetSRID(ST_MakePoint(:lng, :lat), 4326), 2193), 2000);
```

### Design decisions (2026-12-19)
1. Surrogate key; MoE number as a column with a partial unique index (open rows only).
2. Store in NZTM 2193 (metres); convert to 4326 only for the API output.
3. `school_type` as plain text (an outside source may add types).
4. Zones in their own table (optional, one-to-many, big polygons, different source).
5. Re-import: staging table + upsert + mark closed, one transaction.
6. Closed schools: keep, with `status` and `closed_at`.
7. GIST index on `geom`, used by bbox (`&&`) and `ST_DWithin` queries.

---

## Task list

### Slice 1: schools
- [x] Answer the design questions; update the schema
- [x] Download the Schools Directory CSV; check columns and licence
- [x] Create schema `newhere` in the local `postgres` database, and the `schools` + `school_zones` tables
- [x] Import scripts (Python): schools CSV and zones TAB → staging → upsert (all NZ)
- [x] FastAPI: `GET /api/schools?bbox=...` returning GeoJSON; check it at `/docs`
- [ ] React: map with school dots and a detail panel
- [ ] A few tests (API: pytest; UI: Vitest + RTL)

### School dashboard (planned 2026-12-22)
- [ ] Plan and decisions: `docs/school-dashboard-plan.md` (ERO, NCEA, demand index, school community facts)

### Suburb panel (later, decided 2026-12-22)
- [x] Suburb panel "At a glance" (2026-12-23): household income (ranked among suburbs), population + share aged 5–17, degree share, ethnic mix donut, own vs rent, born overseas, new arrivals (< 5 years), crowding. From the census SA1 files we already have; built by `etl/build_suburb_profile.py`. Rent table below.

### Portal
- [x] Decide repo layout and URLs (paths: `/` showcase, `/i-am-new-here` map)
- [x] Simple first version: project cards (preview left, info right; data in `frontend/src/constants/projects.ts`)
- [ ] Real screenshot for "I am new here" (now a drawn placeholder); GitHub link once the repo is public

### Before Slice 4
- [ ] Check Hamilton bus data: is there a public GTFS feed? Are school buses in it?
