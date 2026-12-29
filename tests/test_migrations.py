"""The database has every table the app expects, with the agreed topic prefixes."""

import psycopg
import pytest

from app.core.config import settings

EXPECTED_TABLES = {
    "meta_migrations",
    "meta_data_sources",
    "area_sa2",
    "area_boundaries",
    "area_suburb_sa2",
    "area_sa1",
    "census_sa1_ages",
    "census_sa1_profile",
    "census_suburb_profile",
    "rent_bonds",
    "school_directory",
    "school_zones",
    "school_rolls",
    "school_roll_year_levels",
    "school_years_taught",
    "school_zone_population",
    "school_rent_areas",
    "school_rent_premium",
    "school_ero_reviews",
    "school_ero_judgements",
    "school_ncea_by_eqi_group",
    "school_eqi_group_ranges",
    "trail_tracks",
    "trail_external_photos",
    "trail_tracks_all",
    "trail_track_route",
    "trail_track_3d",
    "trail_huts",
    "trail_campsites",
    "trail_nz_gazetteer",
    "trail_osm_facilities",
    "trail_regional_boundaries",
    "trail_weather_station",
    "trail_search_index",
    "trail_nz_8m_dem",
    "trail_doc_pages",
    "trail_doc_photos",
    "user_accounts",
    "user_sessions",
    "user_item_marks",
    "user_comments",
    "user_search_history",
}
PREFIXES = ("meta_", "area_", "census_", "rent_", "school_", "trail_", "user_")
POSTGIS_TABLES = {"spatial_ref_sys"}  # created by the PostGIS extension, not by us


@pytest.fixture(scope="module")
def tables() -> set[str]:
    with psycopg.connect(settings.psycopg_dsn) as conn:
        rows = conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        return {r[0] for r in rows} - POSTGIS_TABLES


def test_all_tables_exist(tables):
    assert EXPECTED_TABLES <= tables, f"missing: {EXPECTED_TABLES - tables}"


def test_every_table_has_a_topic_prefix(tables):
    assert all(t.startswith(PREFIXES) for t in tables), sorted(
        t for t in tables if not t.startswith(PREFIXES)
    )
