# Data import (ETL)

Loads open NZ government data into the `nzgeo` database. Uses the same `.env` and venv
as the API. Also needs GDAL (`ogr2ogr`, `brew install gdal`).

Run every script as a module from the project folder (`python -m etl.<topic>.<script>`).
Each import runs in one transaction (all or nothing) and records itself in
`meta_data_sources`.

## Run order

```bash
.venv/bin/python -m db.migrate                       # create / update the tables

# areas
.venv/bin/python -m etl.areas.import_sa2 data/raw/statsnz-statistical-area-2-2019-generalised-SHP.zip
.venv/bin/python -m etl.areas.import_boundaries data/raw/statsnz-territorial-authority-2025-SHP.zip

# census
.venv/bin/python -m etl.census.import_census \
    data/raw/statsnz-statistical-area-1-2023-generalised-SHP.zip \
    data/raw/census-2023-sa1-wide.csv data/raw/census-2023-sa1-households-wide.csv
.venv/bin/python -m etl.census.build_suburb_profile  # reads the tables above only

# rent (after import_sa2)
.venv/bin/python -m etl.rent.import_rents data/raw/rent-quarterly-sa2.csv

# schools
.venv/bin/python -m etl.schools.import_schools data/raw/schools-directory.csv
.venv/bin/python -m etl.schools.import_zones data/raw/Enrolmentschememaster.zip
.venv/bin/python -m etl.schools.import_rolls data/raw/student-rolls-by-school-2010-2026.xlsx
.venv/bin/python -m etl.schools.import_ncea data/raw/nzqa-ncea-by-eqi-group-2025.csv
.venv/bin/python -m etl.schools.import_eqi_groups data/raw/EQI-Band-Group-Ranges-2026.xlsx
.venv/bin/python -m etl.schools.fetch_ero   # downloads ERO pages + PDFs (~1.5 h, resumable)
.venv/bin/python -m etl.schools.import_ero  # parses the saved files (local only)

# school facts (read database tables only)
.venv/bin/python -m etl.schools.build_school_years     # after school or roll imports
.venv/bin/python -m etl.schools.build_zone_population  # after zones, school years or census (~6 min)
.venv/bin/python -m etl.schools.build_rent_premium     # after rent or zone imports (~1.5 min)

# trails (KiwiTrail): all trail_* tables from the files in data/raw/kiwitrail/ (~1 min)
.venv/bin/python -m etl.trails.rebuild_all             # DEM folder: ~/Downloads/lds-nz-8m-...
.venv/bin/python -m etl.trails.rebuild_all /path/to/dem-tiles
```

- Schools before zones (every zone belongs to a school). Schools missing from a newer
  file are marked closed, never deleted.
- Rents keep the latest 8 quarters.
- `import_rolls` replaces all years each time; it finds columns by header name because
  the sheet layout changes between years.
- ERO is two steps on purpose: `fetch_ero` downloads (1 request every 2 s, own
  User-Agent, skips saved files, stops on 403/429) into `data/raw/ero/`; `import_ero`
  parses those files and never contacts ERO, so the parser can be fixed and re-run
  freely. Needs `pdftotext` (`brew install poppler`). Re-fetch once a term with
  `fetch_ero --max-age 90`.
- `build_school_years` narrows each school's MoE type range (the years it may teach) to
  the years it really teaches, from the last 3 rolls by year level.
- `build_zone_population`: people living in each zone (or, without a zone, the school's
  suburb and the suburbs touching it).
- `build_rent_premium`: rent inside vs outside each zone.

- `import_sa2` before `import_boundaries`: suburbs are the SA2 2019 areas for now.
- `import_boundaries`: 67 districts + 2,159 suburbs, each suburb linked to the district
  holding most of it, and to its SA2 (`area_suburb_sa2`) for rent.
- `import_census`: SA1 shapes + two Stats NZ "wide" files; columns are found by their
  labels, never by position; `c` (suppressed) becomes NULL.
- KiwiTrail (`etl/trails/`, step 9): `rebuild_all` runs these in order; each can also
  run alone (`python -m etl.trails.<script> <file>`):
  `import_regions`, `import_tracks` (also splits each track into routes),
  `import_tracks_all`, `import_huts`, `import_campsites`, `import_gazetteer`,
  `import_osm_facilities`, `import_weather_stations` (needs the gazetteer),
  `build_weather_links` (nearest station, in degrees, as the old app did),
  `import_dem_index`, `build_elevation` (heights every 10 m from the 8 m DEM: route
  profiles + 3D lines; needs routes and the tile index),
  `build_search_index` (step 11: every searchable name, ~4 s; needs all the trail
  tables and the area tables from `etl/areas`).
  Ids restart at 1 in file order. Emptying `trail_tracks` also empties routes and 3D
  lines, so after `import_tracks` run `build_weather_links`, `build_elevation` and
  `build_search_index`.
- DOC pages for the detail page (not in `rebuild_all`; it downloads from DOC):
  `fetch_doc_pages` saves the DOC page of every track, hut and campsite
  (`source_page_url`, ~2,580 pages, 1 request/s, ~45 min) into `data/raw/doc_pages/`
  as `<DOC link id>.html.gz`. Like `fetch_ero`: reads robots.txt first, skips saved
  files, stops on 403/429. Re-fetch every week or two with `--max-age 14` (alerts
  change). Then `parse_doc_pages` (never contacts DOC, ~3 s for all pages) reads them
  into `data/processed/doc_pages.jsonl`, one page per line (name, intro, photos with
  credit + licence, key facts, notices, sections as text blocks, related items,
  visitor centre), and prints a report (how many pages have each part, photos by
  licence) so a missed rule shows up as a low count. `--show <link id>` prints one
  page. It uses `html_tree.py` (a small tree on Python's html.parser, no new package).
  Alerts are not on the pages (DOC loads them from `/api/`, which robots.txt blocks).
  Then `load_doc_pages` (after migration 011, <1 s) replaces all rows of
  `trail_doc_pages` (one row per DOC page, keyed by DOC's link id; nested parts in
  JSONB) and `trail_doc_photos` (position 0 = hero, credit, licence), and prints how
  many tracks, huts and campsites have their page. An item finds its page with
  `trail_doc_link_id(source_page_url) = link_id`, so re-importing the items with new
  ids doesn't break the link. The saved HTML is kept until Alex says to delete it.
  Full order: `fetch_doc_pages` → `parse_doc_pages` → `load_doc_pages`.
- `build_search_index` keeps 44,877 of the 54,647 LINZ place names: it drops undersea
  and official-only types (seamounts, appellations, local authorities...), types a
  better source gives (Suburb from Stats NZ, Track from DOC), replaced or discontinued
  names, and names outside every region (Antarctica, the sub-Antarctic islands, the
  sea). Each name's region comes from the regional council outline it lies in (the
  gazetteer has a region for only 838 names). Weights are in the script.
- The DEM (15 GB of GeoTIFF tiles, WGS84) stays outside the repo and the database;
  `trail_nz_8m_dem` stores each tile's path. GDAL's command-line tools read it
  (`gdal_translate`, `gdalinfo`, `gdallocationinfo`), so no Python raster library.
- `niwa_weather_stations.csv` (in the repo): NIWA's widget list matched to LINZ place
  names. Made once in the old app (browser scraping + fuzzy name matching); kept as
  data because those were one-off research steps.
- Checked against the Droplet's data (2026-12-23): all rows and values the same,
  except: route ids (the old ones came from an unordered insert; the API finds routes
  by track + route number), gazetteer/OSM/region ids (the old tables started at
  300/2/18 after earlier loads), `.0` endings the old pandas load added to 3 gazetteer
  text columns, `shape_length` (empty in the old table), the `area` of 5 replaced DEM
  tiles, and 35 route profiles from an older run (the new ones equal the newest 3D
  lines: 1,107,235 heights identical).
- `load_from_kiwitrail` (step 8) is kept as the reference: it copies the old app's
  `kiwi_*` tables from `kiwitrail_live`, the restored dump of the Droplet's database
  (`data/raw/kiwitrail/kiwi_live-2026-12-23.dump`; restore with `createdb
  kiwitrail_live`, `CREATE EXTENSION postgis`, `pg_restore -d kiwitrail_live
  --no-owner --no-acl <dump>`).
- `build_suburb_profile`: adds SA1 facts up per suburb; a topic only counts SA1s where
  all its numbers are known.

## Data files (not in git: `data/raw/`)

| File | Where | Licence |
|---|---|---|
| `statsnz-statistical-area-2-2019-generalised-SHP.zip` | [Stats NZ Datafinder](https://datafinder.stats.govt.nz/): "Statistical Area 2 2019 (generalised)". **Must be 2019 (or 2018)**: the rent data uses those codes | CC BY 4.0, Stats NZ |
| `statsnz-territorial-authority-2025-SHP.zip` | Stats NZ Datafinder: "Territorial Authority 2025" (a newer year also works) | CC BY 4.0, Stats NZ |
| `statsnz-statistical-area-1-2023-generalised-SHP.zip` | Stats NZ Datafinder: "Statistical Area 1 2023 (generalised)" | CC BY 4.0, Stats NZ |
| `census-2023-sa1-wide.csv` | https://files.data.stats.govt.nz/csv/CEN23_TBT_012_WIDE_SA1.csv (individuals) | CC BY 4.0, Stats NZ |
| `census-2023-sa1-households-wide.csv` | https://files.data.stats.govt.nz/csv/CEN23_TBT_011_WIDE_SA1.csv (households) | CC BY 4.0, Stats NZ |
| `rent-quarterly-sa2.csv` | [Tenancy Services: rental bond data](https://www.tenancy.govt.nz/about-tenancy-services/data-and-statistics/rental-bond-data/): "detailed quarterly tenancy" file | CC BY 4.0, MBIE |
| `schools-directory.csv` | [data.govt.nz: Directory of Educational Institutions](https://catalogue.data.govt.nz/dataset/directory-of-educational-institutions) → "Schools Directory [.csv]" | CC BY 4.0, Ministry of Education |
| `Enrolmentschememaster.zip` | [Education Counts: school enrolment zones](https://www.educationcounts.govt.nz/data-services/school-enrolment-zones) (open in a browser) | Ministry of Education (check page) |
| `student-rolls-by-school-2010-2026.xlsx` | [Education Counts: school rolls](https://www.educationcounts.govt.nz/statistics/school-rolls): "Student rolls by school" workbook | CC BY 4.0, Ministry of Education |
| `nzqa-ncea-by-eqi-group-2025.csv` | [NZQA secondary school statistics](https://www2.nzqa.govt.nz/ncea/understanding-secondary-quals/secondary-school-stats/) → national, School Equity Index Group CSV | NZQA (check page) |
| `EQI-Band-Group-Ranges-2026.xlsx` | [Education Counts: School Equity Index Bands and Groups](https://www.educationcounts.govt.nz/data-services/guidelines/school-equity-index-bands-and-groups) (open in a browser) | CC BY 4.0, Ministry of Education |
| `ero/` | saved by `fetch_ero` from [ERO review reports](https://www.ero.govt.nz/review-reports) | CC BY 4.0, ERO |
| `kiwitrail/DOC_Walking_Experiences.geojson`, `DOC_Tracks_EAM.geojson`, `DOC_Huts.geojson`, `DOC_Campsites.geojson` | [DOC open data](https://doc-deptconservation.opendata.arcgis.com/): "Walking Experiences", "Tracks", "Huts", "Campsites" → GeoJSON (downloaded 2025–2026; file names shortened) | CC BY 4.0, DOC |
| `kiwitrail/gaz_csv.csv` | [NZ Gazetteer](https://gazetteer.linz.govt.nz/) → CSV download of all names | CC BY 4.0, LINZ |
| `kiwitrail/osm_resources.geojson` | OpenStreetMap, exported with [Overpass Turbo](https://overpass-turbo.eu/): NZ toilets, parking, drinking water, shelters, viewpoints, picnic sites, peaks | ODbL, OpenStreetMap contributors |
| `kiwitrail/statsnz-regional-council-2025-SHP.zip` | Stats NZ Datafinder: "Regional Council 2025 (generalised)", WGS84 | CC BY 4.0, Stats NZ |
| `~/Downloads/lds-nz-8m-digital-elevation-model-2012-GTiff/` (15 GB, outside the repo) | [LINZ Data Service: NZ 8m DEM (2012)](https://data.linz.govt.nz/layer/51768-nz-8m-digital-elevation-model-2012/) → GeoTIFF, WGS84 | CC BY 4.0, LINZ |

## Changing the database

Never edit an applied migration. Add `db/migrations/NNN_description.sql` (next number)
and run `python -m db.migrate`. `--status` lists applied / pending files.
