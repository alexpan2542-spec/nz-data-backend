"""Shared helpers for the import scripts.

Run every script as a module from the project folder, e.g.
    .venv/bin/python -m etl.areas.import_sa2 data/raw/<file>.zip
so `etl.` and `app.` imports work and the database comes from the same .env as the API.

The ETL uses plain psycopg (not SQLAlchemy): its COPY command loads 100,000s of rows
far faster than INSERTs, and ogr2ogr (GDAL) loads map files straight into PostGIS.
"""

import os
import subprocess
import sys
import zipfile
from pathlib import Path

import psycopg
from psycopg.conninfo import conninfo_to_dict

from app.core.config import settings

DSN = settings.psycopg_dsn
DATA_DIR = Path(__file__).resolve().parent.parent / "data"  # raw downloads: data/raw/

# Credits for each dataset (shown in the app's "Where the data comes from").
SOURCES = {
    "moe_schools": {
        "name": "Schools Directory",
        "publisher": "Ministry of Education",
        "licence": "CC BY 4.0",
        "url": "https://catalogue.data.govt.nz/dataset/directory-of-educational-institutions",
    },
    "moe_zones": {
        "name": "School enrolment zones (Enrolment Scheme Master)",
        "publisher": "Ministry of Education",
        "licence": "CC BY 4.0",  # TODO: confirm on the Education Counts page
        "url": "https://www.educationcounts.govt.nz/data-services/school-enrolment-zones",
    },
    "stats_sa2_2019": {
        "name": "Statistical Area 2 2019 (generalised)",
        "publisher": "Stats NZ",
        "licence": "CC BY 4.0",
        "url": "https://datafinder.stats.govt.nz/",
    },
    "stats_ta": {
        "name": "Territorial Authority",
        "publisher": "Stats NZ",
        "licence": "CC BY 4.0",
        "url": "https://catalogue.data.govt.nz/dataset/territorial-authority-2025",
    },
    "moe_rolls": {
        "name": "Student rolls by school (1 July)",
        "publisher": "Ministry of Education (Education Counts)",
        "licence": "CC BY 4.0",
        "url": "https://www.educationcounts.govt.nz/statistics/school-rolls",
    },
    "moe_eqi_groups": {
        "name": "School Equity Index Bands and Groups ranges",
        "publisher": "Ministry of Education (Education Counts)",
        "licence": "CC BY 4.0",
        "url": "https://www.educationcounts.govt.nz/data-services/guidelines/school-equity-index-bands-and-groups",
    },
    "nzqa_ncea_eqi": {
        "name": "NCEA attainment by School Equity Index group",
        "publisher": "New Zealand Qualifications Authority (NZQA)",
        "licence": "CC BY 4.0",  # TODO: confirm on NZQA's statistics page
        "url": "https://www2.nzqa.govt.nz/ncea/understanding-secondary-quals/secondary-school-stats/",
    },
    "ero_reviews": {
        "name": "ERO school reports",
        "publisher": "Education Review Office",
        "licence": "CC BY 4.0",
        "url": "https://www.ero.govt.nz/review-reports",
    },
    "stats_census_2023": {
        "name": "2023 Census totals by topic for individuals and households, SA1",
        "publisher": "Stats NZ",
        "licence": "CC BY 4.0",
        "url": "https://explore.data.stats.govt.nz/",
    },
    "mbie_rent": {
        "name": "Rental bond data (detailed quarterly, by SA2)",
        "publisher": "Ministry of Business, Innovation and Employment (Tenancy Services)",
        "licence": "CC BY 4.0",
        "url": "https://www.tenancy.govt.nz/about-tenancy-services/data-and-statistics/rental-bond-data/",
    },
    # --- KiwiTrail (etl/trails/) ---
    "doc_walking_experiences": {
        "name": "DOC Walking Experiences",
        "publisher": "Department of Conservation",
        "licence": "CC BY 4.0",
        "url": "https://doc-deptconservation.opendata.arcgis.com/",
    },
    "doc_tracks_eam": {
        "name": "DOC Tracks (asset system)",
        "publisher": "Department of Conservation",
        "licence": "CC BY 4.0",
        "url": "https://doc-deptconservation.opendata.arcgis.com/",
    },
    "doc_huts": {
        "name": "DOC Huts",
        "publisher": "Department of Conservation",
        "licence": "CC BY 4.0",
        "url": "https://doc-deptconservation.opendata.arcgis.com/",
    },
    "doc_campsites": {
        "name": "DOC Campsites",
        "publisher": "Department of Conservation",
        "licence": "CC BY 4.0",
        "url": "https://doc-deptconservation.opendata.arcgis.com/",
    },
    "linz_gazetteer": {
        "name": "New Zealand Gazetteer (place names)",
        "publisher": "Toitū Te Whenua Land Information New Zealand (LINZ)",
        "licence": "CC BY 4.0",
        "url": "https://gazetteer.linz.govt.nz/",
    },
    "osm_facilities": {
        "name": "Toilets, parking, shelters, viewpoints, picnic sites and peaks",
        "publisher": "OpenStreetMap contributors",
        "licence": "ODbL 1.0",
        "url": "https://www.openstreetmap.org/copyright",
    },
    "stats_regional_council": {
        "name": "Regional Council 2025",
        "publisher": "Stats NZ",
        "licence": "CC BY 4.0",
        "url": "https://datafinder.stats.govt.nz/",
    },
    "linz_dem_8m": {
        "name": "NZ 8m Digital Elevation Model (2012)",
        "publisher": "Toitū Te Whenua Land Information New Zealand (LINZ)",
        "licence": "CC BY 4.0",
        "url": "https://data.linz.govt.nz/layer/51768-nz-8m-digital-elevation-model-2012/",
    },
    "doc_pages": {
        "name": "Track, hut and campsite pages (text and photo links)",
        "publisher": "Department of Conservation",
        "licence": "CC BY 4.0 (photos: the licence in each caption)",
        "url": "https://www.doc.govt.nz/footer-links/copyright/",
    },
    "niwa_weather": {
        "name": "Weather forecast widgets (parks and national parks)",
        "publisher": "NIWA",
        "licence": "NIWA terms of use",  # TODO: confirm on weather.niwa.co.nz
        "url": "https://weather.niwa.co.nz/",
    },
}


def connect() -> psycopg.Connection:
    """A connection whose `with` block is one transaction: all or nothing."""
    return psycopg.connect(DSN)


def update_data_source(conn: psycopg.Connection, key: str, version: str, row_count: int) -> None:
    """Record that a dataset was imported (inside the import's transaction)."""
    s = SOURCES[key]
    conn.execute(
        """
        INSERT INTO meta_data_sources
            (key, name, publisher, licence, url, source_version, last_imported_at, row_count)
        VALUES (%s, %s, %s, %s, %s, %s, now(), %s)
        ON CONFLICT (key) DO UPDATE SET
            name = EXCLUDED.name, publisher = EXCLUDED.publisher, licence = EXCLUDED.licence,
            url = EXCLUDED.url, source_version = EXCLUDED.source_version,
            last_imported_at = now(), row_count = EXCLUDED.row_count
        """,
        (key, s["name"], s["publisher"], s["licence"], s["url"], version, row_count),
    )


def gdal_path(path: str, extensions: tuple[str, ...] = (".shp",)) -> str:
    """A path GDAL can open: the file itself, or the one map file inside a .zip."""
    if not path.lower().endswith(".zip"):
        return path
    with zipfile.ZipFile(path) as z:
        inner = [n for n in z.namelist() if n.lower().endswith(extensions)]
    if len(inner) != 1:
        sys.exit(f"Expected one {'/'.join(extensions)} file in the zip, found: {inner}")
    return f"/vsizip/{os.path.abspath(path)}/{inner[0]}"


def ogr2ogr(source: str, staging: str, *options: str) -> None:
    """Run GDAL's ogr2ogr: load a map file into a staging table in our database.
    The caller drops the staging table when it is done."""
    gdal_dsn = " ".join(f"{k}={v}" for k, v in conninfo_to_dict(DSN).items())
    print(f"Loading {source} into {staging} ...")
    subprocess.run(
        [
            "ogr2ogr", "-f", "PostgreSQL", f"PG:{gdal_dsn}", source,
            # don't create GDAL's own "ogr_system_tables" schema in our database
            "--config", "OGR_PG_ENABLE_METADATA", "NO",
            "-nln", staging, "-overwrite",
            "-lco", "GEOMETRY_NAME=geom", "-lco", "SPATIAL_INDEX=NONE",
            *options,
        ],
        check=True,
    )  # fmt: skip


def ogr_load(source: str, staging: str, *extra: str) -> None:
    """Load a map file as NZTM multipolygons (column `geom`). `extra` = more ogr2ogr
    options, e.g. "-sql", "SELECT ..."."""
    ogr2ogr(
        source,
        staging,
        "-t_srs", "EPSG:2193",  # NZTM, whatever projection the download used
        "-nlt", "PROMOTE_TO_MULTI",
        *extra,
    )  # fmt: skip
