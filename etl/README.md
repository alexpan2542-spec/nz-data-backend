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

## Changing the database

Never edit an applied migration. Add `db/migrations/NNN_description.sql` (next number)
and run `python -m db.migrate`. `--status` lists applied / pending files.
