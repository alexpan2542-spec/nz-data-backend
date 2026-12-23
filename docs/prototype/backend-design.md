# Backend Design: Database and API

Status: **approved** by Alex (2026-12-20). **Phases A and B built** (2026-12-20). **All 13 endpoints exist**: transport, places and
addresses return SAMPLE data (`"sample": true`) until Phases C–E, so the frontend can be built now.

The app answers one question for a new family: **"What is it like to live here?"**
Click a point on the map (or search an address) → school zones, nearby schools, typical rent,
buses and family services.

---

## 1. Principles

| Topic | Rule |
|---|---|
| Database | Schema `newhere` in the shared database. Geometry stored in **NZTM (EPSG:2193)** |
| Data coverage | Import **all of NZ** when the file is national; the UI starts in Hamilton |
| Keys | Surrogate `id` + the source's own ID as a unique column (`moe_number`, `gtfs_stop_id`…) |
| API style | Read-only, `GET` only, no login. Prefix `/api`. JSON |
| Map layers | **GeoJSON** FeatureCollections, coordinates `[lng, lat]` in WGS84 |
| Input points | `lat`, `lng` query parameters (WGS84). Areas: `bbox=minLng,minLat,maxLng,maxLat` |
| Limits | Every bbox endpoint returns at most 2,000 features (`truncated: true` if cut) |
| Errors | `422` for bad input, `404` for unknown IDs, JSON body `{"detail": "..."}` |
| Caching | `Cache-Control: public, max-age=3600`: the data changes a few times a year |
| Credits | Every import updates `data_sources`, shown in the app's "Data sources" page |

---

## 2. Database tables

✅ = exists now. New tables follow the same pattern (identity `id`, `imported_at`, `updated_at`).

### Schools and zones (Slices 1–2)
| Table | Key columns | Notes |
|---|---|---|
| ✅ `schools` | `moe_number`, `name`, `school_type`, `authority`, `eqi`, `roll`, `has_enrolment_scheme`, `sa2_code`, `geom Point` | Status open / proposed / closed |
| ✅ `school_zones` | `moe_poly_id`, `school_id → schools`, `name`, `effective_from`, `geom MultiPolygon` | Several zones per school possible |

One small addition to `schools`: a `level` column (`primary`, `intermediate`, `secondary`,
`composite`, `other`) worked out from `school_type` during import, so the UI can filter with
simple buttons. The MoE text stays in `school_type`.

### Rent (Slice 3)
| Table | Key columns | Notes |
|---|---|---|
| ✅ `sa2_areas` | `sa2_code` (unique), `name`, `geom MultiPolygon`, `geom_display` (simplified ~10 m, for the map) | Stats NZ SA2 boundaries, **same version as the rent data: SA2 2018/2019 codes** (checked 2026-12-20) |
| ✅ `rents` | `sa2_id → sa2_areas`, `quarter date`, `dwelling_type` (`all`, `house`, `apartment`, `flat`, `room`, `boarding_house`), `bedrooms text` (`1`,`2`,`3`,`4`,`5+`,`all`), `bond_count`, `median_rent`, `lower_quartile`, `upper_quartile` | Unique (`sa2_id`, `quarter`, `dwelling_type`, `bedrooms`). Keep the last **8 quarters** (2 years, enough for a trend) |

Rent file facts (checked 2026-12-20): `detailed-quarterly-tenancy-…csv`, 222,616 rows, 27 quarters
(2020 Q1 → 2026 Q3), 1,955 SA2 areas. Dates are `d/mm/yyyy`; `NULL` text for missing values;
`Location Id` `-99` = all NZ and `NULL` = unknown area (skip both). MBIE already removes medians
for very small samples (smallest count with a median: 6 bonds), so we show "not enough data" when
the median is NULL. Bedroom values outside `1–4`, `5+`, `ALL` (`NA`, `0`, `5`, `6`…) are skipped.

**Important:** the schools file uses **SA2 2023** codes (e.g. `175301`), the rent file uses the
older codes (`175300`), because Stats NZ split some areas in 2023. Codes can't be joined: rent is
found **spatially** (which SA2 2019 polygon contains the point).

### Transport (Slice 4)
From the regional **GTFS** feed (the standard public transport timetable format).
| Table | Key columns | Notes |
|---|---|---|
| `bus_stops` | `gtfs_stop_id` (unique), `code`, `name`, `geom Point` | |
| `bus_routes` | `gtfs_route_id` (unique), `short_name` (e.g. "1"), `long_name`, `colour`, `geom MultiLineString` | Line built from GTFS `shapes` |
| `bus_route_stops` | `route_id → bus_routes`, `stop_id → bus_stops` | Many-to-many: which routes stop here |

V1 shows stops and routes only. Travel times = version 2 (needs a routing engine).

### Family services (Slice 5)
One generic table for all point layers, so a new layer = new import, **no new table or endpoint**.
| Table | Key columns | Notes |
|---|---|---|
| `places` | `category` (`ece`, `library`, `supermarket`, `park`, `gp`…), `source`, `source_id`, `name`, `address`, `geom Point`, `details jsonb` | Unique (`source`, `source_id`). `details` holds category-specific fields |
| `place_categories` | `key` (PK), `label` ("Early childhood centre"), `icon`, `sort_order` | Lookup table: drives the map legend |

Start with **ECE centres** (same MoE page as the schools CSV, CC BY 4.0). OpenStreetMap layers
(supermarkets, parks…) later: their licence (ODbL) needs a separate check.

### Address search (Slice 6)
| Table | Key columns | Notes |
|---|---|---|
| `addresses` | `linz_address_id` (unique), `full_address`, `suburb`, `town`, `geom Point` | LINZ NZ Addresses (CC BY 4.0). Import **Waikato only** at first (national file is ~2.3M rows). `pg_trgm` index on `full_address` for fast "type-ahead" search |

Why our own table: free, no API key, no usage limits, and a good interview story (trigram search).

### Metadata
| Table | Key columns | Notes |
|---|---|---|
| ✅ `data_sources` | `key` (unique: `moe_schools`, `moe_zones`, `mbie_rent`…), `name`, `publisher`, `licence`, `url`, `source_version`, `last_imported_at`, `row_count` | Each ETL script updates its row at the end |

**Diagram**
```
schools 1───* school_zones          sa2_areas 1───* rents
   │ sa2_code (text, not FK)            │
   └────────────────────────────────────┘
bus_routes *───* bus_stops  (via bus_route_stops)
places *───1 place_categories       addresses       data_sources
```
`schools.sa2_code` is plain text, not a foreign key: the schools file may use a different SA2
version from the rent data. The location summary uses a spatial join instead.

---

## 3. API endpoints

✅ = real data · 🧪 = exists, returns SAMPLE data until its phase is built.

### Map layers (GeoJSON)
| Endpoint | Returns |
|---|---|
| ✅ `GET /api/schools?bbox=…&level=primary` | School points. `level` optional, repeatable. Each has `years` ("Y1–8", "Y9–13"; same rule as the search tags, `app/school_years.py`) for the map label |
| ✅ `GET /api/schools/{id}/zones` | The school's zone polygons (drawn when a school is clicked) |
| ✅ `GET /api/areas?bbox=…&bedrooms=3` | Suburbs from `newhere.areas` (`id` = `areas.id`, `name`, `town_city`, `sa2_code`, a point inside: `lat`/`lng`) with one `headline_rent` for the map marker: all dwelling types, `bedrooms` bedrooms (default 3), the newest quarter with a median in the **last 12 months** (MBIE leaves out medians with few bonds; latest quarter only would give ~680 of 2,159 suburbs, 12 months gives ~1,150). Rent is per SA2, so each suburb uses the SA2 it overlaps most (`area_sa2`). Water areas left out. Simplified shapes for speed. `/api/location/summary` uses the same areas |
| ✅ `GET /api/areas/{id}/rent` | A suburb's rent table for the side panel: `{suburb, source: {name, publisher, url, note}, rows: [{dwelling_type, bedrooms, quarter, median, lower_quartile, upper_quartile, bond_count, small_sample}]}`. One row per dwelling type + bedrooms, each the newest figure in the last 12 months; rows without a median are left out; rows come in display order. Only `suburb_rent_rows()` knows the source (MBIE bonds per SA2): a new rent source changes the backend, not this shape. 404 for unknown ids and for cities |
| 🧪 `GET /api/transport/stops?bbox=…` | Bus stops, with route numbers in properties |
| 🧪 `GET /api/transport/routes?bbox=…` | Bus route lines |
| 🧪 `GET /api/places?bbox=…&category=ece` | Family services. `category` repeatable |

### Details and questions (JSON)
| Endpoint | Returns |
|---|---|
| ✅ `GET /api/schools/{id}` | Full school details + zone status (`zoned` / `no_zone` / `written_only`) + its zones (names, dates; no shapes) |
| ✅ `GET /api/schools/{id}/dashboard` | School dashboard: `community` (roll, ethnicity, EQI + percentile, donations), `demand` (index = average of the roll growth and rent premium rankings; zone shown as a fact), `rolls` (1 July roll history + 5-year change ranked within school type), `rent_premium` (3-bed rent inside vs near the zone, ranked within school level), `ncea` (NZQA results for students at schools in the same EQI group, 2019–latest; context only, null for schools without NCEA), `zone_population` (children of the school's ages living in the zone, 2023 Census; roll ÷ children; "not applicable" without a zone), `ero` (latest new-format ERO report: every area's judgement + reason, counts, health and safety; older reports as links) and `sources`; `demand`, `ncea`, `ero` are null until their phases are done. See `school-dashboard-plan.md` |
| ✅ `GET /api/zones/at?lat=…&lng=…` | Schools whose zone contains the point: `current` and `upcoming` (future `effective_from`) |
| ✅ `GET /api/location/summary?lat=…&lng=…&bedrooms=3` (schools, zones, area, rent) | **The main call** (see below) |
| 🧪 `GET /api/addresses/search?q=…&limit=10` | `[{id, full_address, lat, lng}]` for the search box |
| ✅ `GET /api/search-index` | Everything the search box can find, in one download: `{groups: [{type, label, items: [{id, name, subtitle, lat, lng, bbox?, tags: [{kind, value, label}]}]}]}`. Groups, all from `newhere.areas` except schools: **cities & districts** (the 67 councils; `id` = `areas.id`; subtitle = open schools inside the boundary; point and `bbox` from the land-only outline), **suburbs** (SA2 2019 areas for now, water left out; `id` = `areas.id`, the same id as `/api/areas`, so the map can highlight it; subtitle = `town_city`, so "Hillcrest East, Hamilton City" and "Hillcrest East, Auckland" can be told apart) and **schools**. Tags = small labels; the API gives meaning (`kind`, `value`), the frontend picks colours. Schools: `years` (Years 1–8 … Years 9–13; MoE's Year 15 shown as 13), `authority` (public / state_integrated / private / charter), `zone` (zoned / written_only / no_zone). About 4,800 items (67 cities, 2,159 suburbs, ~2,560 open schools), ~156 kB gzipped. The frontend loads it once and filters in the browser. Addresses stay a server-side search (too many) |
| ⏸ `GET /api/locate` | On hold: replaced by the browser Geolocation API (see the note below) |
| 🧪 `GET /api/place-categories` | Categories for the map legend |
| ✅ `GET /api/sources` | Data credits and freshness |
| ✅ `GET /api/health` | `{"status": "ok"}` |

### `GET /api/location/summary` (one click = one request)
```json
{
  "point": {"lat": -37.80, "lng": 175.27},
  "area":  {"sa2_code": "…", "name": "Hamilton Lake", "territorial_authority": "Hamilton City"},
  "zones": {
    "current":  [{"school_id": 1, "school_name": "Hamilton West School", "zone_name": "…", "level": "primary"}],
    "upcoming": [{"…": "…", "effective_from": "2027-01-01"}]
  },
  "nearby_schools": [{"id": 2, "name": "…", "level": "secondary", "distance_m": 850, "in_zone": true}],
  "rent": {"bedrooms": "3", "quarter": "2026-09-01", "median": 650, "lower_quartile": 590,
           "upper_quartile": 720, "bond_count": 41, "median_year_ago": 630},
  "transport": {"sample": true, "radius_m": 500, "stops_within_radius": 6, "routes": ["1", "8", "17"],
                "nearest_stop_name": "…", "nearest_stop_m": 140},
  "places": {"sample": true, "radius_m": 1000,
             "categories": [{"category": "ece", "label": "Early childhood centre",
                             "count_within_radius": 5, "nearest_name": "…", "nearest_m": 320}]},
  "notes": ["Zone boundaries are approximate. Confirm the address with the school."]
}
```
- Nearby schools: within **2 km**, closest first, max 15.
- `transport` and `places` are SAMPLE data (`"sample": true`) until Phases C and D; the shape is final.
- `notes` carries the product rules (approximate zones, "typical rent for new tenancies").

### `GET /api/locate` (start the map in the user's city) ⏸ on hold (2026-12-21)

> **On hold (2026-12-21):** tested before building: MaxMind placed a Hamilton connection
> (wholesale ISP Devoli) in Auckland. NZ wholesale and mobile networks often register their IP
> blocks in Auckland, so city-level IP lookup is unreliable here. Also, the app's users often look
> at a city they don't live in yet. Replaced by the **browser Geolocation API** in the frontend
> (Wi-Fi/GPS accurate, asks permission when the map opens, "my location" button under the zoom
> buttons). No backend change. The design below is kept for reference.

**Goal:** when the map page opens, start at the user's city instead of always Hamilton.
City level only: no permission popup, no exact address, nothing stored.

**How it works**
1. Read the user's IP address (see "Real IP" below).
2. Look it up in **MaxMind GeoLite2-City**, a free database file on our server (Python package
   `geoip2`). The lookup is local: the IP is **not sent to any other company**, and there is no
   rate limit or cost per request (< 1 ms).
3. GeoLite gives a point (lat/lng), a country and an accuracy radius. Use the point only if:
   country = `NZ` and accuracy radius ≤ 100 km (a bigger radius means "somewhere in NZ", and its
   point is the middle of the country).
4. **PostGIS finds the district that contains the point**: `newhere.areas`, `level = 'district'`,
   the full legal `geom` (it includes the coastal sea, so coastal points still match). If none
   contains it, take the nearest district within 20 km. We don't use GeoLite's city name: its
   names ("Hamilton") don't always match ours ("Hamilton City"), and a point-in-polygon test
   always lands on one of our 67 districts.
5. Return the district in the **same shape as a search-index city item**, so the frontend moves
   the map with the code it already has.

**Response** (always `200`; no district is a normal answer, not an error)
```json
{
  "district": {"id": 12, "name": "Hamilton City", "lat": -37.78, "lng": 175.28,
               "bbox": [175.19, -37.84, 175.35, -37.71]},
  "reason": "located"
}
```
`district` is `null` when `reason` is one of:

| `reason` | When |
|---|---|
| `located` | Found (district is set) |
| `no_ip` | Private or local IP (127.0.0.1, 192.168.…): normal in development |
| `not_found` | IP not in the database |
| `outside_nz` | Country is not NZ |
| `too_vague` | Accuracy radius > 100 km |
| `unavailable` | The GeoLite file is missing (the API still starts; the map uses its default) |

The frontend only needs `district`; `reason` is for debugging and tests.

**Real IP behind Nginx.** On the Droplet, Nginx sits in front of FastAPI, so the request seems
to come from Nginx. Run uvicorn with `--proxy-headers --forwarded-allow-ips=<Nginx address>`: it
then trusts `X-Forwarded-For` **only from Nginx** and puts the real IP in `request.client.host`.
The code never reads `X-Forwarded-For` itself (anyone can send that header).

**Development.** Locally the IP is 127.0.0.1, so the answer is always `no_ip`. For testing:
`GET /api/locate?ip=…` works **only when** the setting `allow_ip_override` is true (`.env`
locally; false by default, so never on the server).

**Privacy and caching**
- The IP is not logged or stored, and no response contains it.
- The answer is **different for every user**, so it must never be cached by a CDN or shared
  cache: this endpoint sends `Cache-Control: private, no-store` (the general cache middleware
  skips it, like `/api/health`).
- NZ Privacy Act: an IP address can be personal information; a local lookup with nothing kept
  is the simplest way to stay safe.

**Settings** (`app/config.py`)
- `geoip_db_path` = `data/geoip/GeoLite2-City.mmdb`, relative to `backend/` (folder added to `.gitignore`: licensed data, ~60 MB)
- `allow_ip_override` = `false`

The file is opened **once** when the app starts (lifespan), not per request.

**Data and licence**
- Needs a free MaxMind account to download GeoLite2-City (Alex creates it; Claude can't).
- The page must show: "This product includes GeoLite2 data created by MaxMind, available from
  https://www.maxmind.com". It goes in `data_sources` (key `geolite2`), so `/api/sources` lists it.
- MaxMind updates the file twice a week; the licence asks you to use a recent copy (check the
  exact terms when signing up). Plan: download again monthly (later: their `geoipupdate` tool on
  the Droplet, run by cron).

**Limits (known and accepted)**
- Mobile networks often route through Auckland or Wellington, so phone users may start there.
- VPN users start wherever their VPN is (or get `outside_nz`).
- It only sets the **starting view**. If the user searches before the answer arrives, the
  frontend ignores the answer.

**Tests** (`tests/test_locate.py`): the GeoLite lookup is a FastAPI dependency, so tests replace
it with a fake (no real `.mmdb` file needed):
- a Hamilton point → Hamilton City; an Auckland point → Auckland
- a point in the sea 5 km off the coast → the nearest district
- Sydney → `outside_nz`; radius 500 km → `too_vague`; unknown IP → `not_found`
- 127.0.0.1 → `no_ip`; no file → `unavailable` (still 200)
- `?ip=` ignored when `allow_ip_override` is false
- header `Cache-Control: private, no-store`

**Frontend (Alex's part, ~15 lines):** when the map page opens, call `/api/locate` once. If
`district` is set and the user hasn't searched yet, fit the map to `district.bbox`. No
selection, no panel, the search box stays empty. Otherwise keep Hamilton.

---

## 4. Code structure

```
backend/app/
├── main.py, config.py, db.py      (exist)
├── geo.py                          shared dependencies: parse_bbox, parse_point, GeoJSON models
└── routers/
    ├── schools.py   zones.py   areas.py   transport.py
    ├── places.py    addresses.py   location.py   sources.py
etl/
├── import_schools.py  import_zones.py        (exist)
├── import_sa2.py  import_rents.py  import_gtfs.py  import_ece.py  import_addresses.py
└── common.py                       shared: staging helpers, safety check, data_sources update
db/
└── schema.sql  →  migrations/      numbered SQL files (001_schools.sql, 002_rent.sql…)
```
Migrations: from now on, **don't drop and recreate** the schema. Each change is a new numbered SQL
file, applied once, so data is never lost. A tiny runner script records applied files in a
`schema_migrations` table. (Alembic is the usual tool; plain SQL files are simpler for now.)

Tests: one test file per router, against the local database (as now).

---

## 5. Build phases

| Phase | What | Needs from Alex |
|---|---|---|
| ✅ **A** | Migrations setup, `level` column, `data_sources`, `geo.py`; endpoints: school details, school zones, zones-at, location summary (schools + zones parts), sources | Nothing: data is ready |
| ✅ **B** | Rent: SA2 + MBIE import, `areas`, rent in summary | Download 2 files (links below) |
| **C** | Transport: GTFS import, stops/routes endpoints, transport in summary | Download Hamilton GTFS (Claude checks the source first) |
| **D** | ECE centres: import + places endpoints | Nothing: same data.govt.nz page as schools |
| **E** | Address search | Download LINZ addresses (free LINZ account needed) |
| ⏸ **F** | On hold: IP city `/api/locate` (replaced by browser geolocation, frontend only) | Free MaxMind account; download **GeoLite2-City** (`.mmdb`) |

Downloads Claude can't do (sites block automated tools or need a login):
- **MBIE rental bond data**, detailed quarterly by SA2: tenancy.govt.nz → Rental bond data.
- **Stats NZ SA2 boundaries** (version to match the rent file): datafinder.stats.govt.nz (free account).
- **LINZ NZ Addresses**: data.linz.govt.nz (free account), Waikato extract.
- **MaxMind GeoLite2-City**: maxmind.com (free account), the `.mmdb` file → `backend/data/geoip/`.

---

## 6. Decisions for Alex to check

1. **`/api/location/summary` as the main call**: one click = one request, instead of the frontend calling 5 endpoints.
2. **Address search with our own LINZ table** (Phase E), not a paid geocoding API.
3. **Rent**: last 8 quarters; hide medians with fewer than 5 bonds.
4. **Places**: one generic table; start with ECE centres; OpenStreetMap later.
5. **Migrations** from now on (no more `DROP SCHEMA`).
6. **Phase order** A → B → C → D → E.
7. ⏸ (on hold) **`/api/locate`**: city from IP with a **local GeoLite2 file**, not a third-party API (privacy,
   no limits, free). District found by **PostGIS point-in-polygon**, not by GeoLite's city name.
8. ⏸ (on hold) **`/api/locate` only sets the starting view**: no selection, no panel; Hamilton stays the
   fallback.
