"""KiwiTrail data in the trail_* tables (built by etl.trails.rebuild_all, step 9)."""

import psycopg
import pytest

# About the size of the data loaded on 2026-12-23: catches an empty or half load
MIN_ROWS = {
    "trail_tracks": 1300,
    "trail_track_route": 2800,
    "trail_track_3d": 2800,
    "trail_huts": 900,
    "trail_campsites": 300,
    "trail_nz_gazetteer": 50000,
    "trail_regional_boundaries": 17,
    "trail_weather_station": 250,
    "trail_nz_8m_dem": 140,
}


@pytest.mark.needs_data
@pytest.mark.parametrize(("table", "minimum"), MIN_ROWS.items())
def test_tables_are_loaded(db, table, minimum):
    assert db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] >= minimum


def test_every_track_has_a_route(db):
    """The map draws a track from its routes: a track without one would be invisible."""
    missing = db.execute(
        """
        SELECT count(*) FROM trail_tracks t
        WHERE NOT EXISTS (SELECT 1 FROM trail_track_route r WHERE r.track_id = t.id)
        """
    ).fetchone()[0]
    assert missing == 0


@pytest.mark.parametrize(
    ("note", "expected"),
    [
        ('No dogs. <a href="https://www.doc.govt.nz/dogs">Dogs</a>', "none"),
        ("Dogs on a leash only. Keep them away from wildlife.", "leash"),
        ("Dogs on a lead only.", "leash"),
        ("Dogs with a DOC permit only. Contact the office.", "permit"),
        (
            "Dogs with a DOC permit for recreational hunting or management purposes only.",
            "permit",
        ),
        ("Dogs allowed. Keep dog under control at all times.", "allowed"),
        ("  no dogs.", "none"),  # spaces and lower case
        ("Not Applicable", None),
        ("", None),
        (None, None),
        ("Something DOC has not written before", None),
    ],
)
def test_dogs_category(db, note, expected):
    """migration 010: DOC's dog sentence -> none / leash / permit / allowed."""
    assert db.execute("SELECT trail_dogs_category(%s)", (note,)).fetchone()[0] == expected


@pytest.mark.needs_data
def test_campsite_dogs_are_filled(db):
    """The old import made every campsite "no dogs". Now most have a category, and
    every campsite with a known sentence got one (unknown ones would be NULL)."""
    with_category, unknown = db.execute(
        """
        SELECT count(dogs),
               count(*) FILTER (WHERE dogs IS NULL AND dogs_note IS NOT NULL
                                AND dogs_note <> 'Not Applicable')
        FROM trail_campsites
        """
    ).fetchone()
    assert with_category >= 290  # 301 of 312 on 2026-12-25
    assert unknown == 0
    categories = {
        row[0]
        for row in db.execute("SELECT DISTINCT dogs FROM trail_campsites WHERE dogs IS NOT NULL")
    }
    assert categories == {"none", "leash", "permit", "allowed"}


def test_3d_lines_have_heights(db):
    """The 3D view needs a height (Z) on every point, and every line belongs to a route."""
    without_z, orphans = db.execute(
        """
        SELECT count(*) FILTER (WHERE NOT ST_HasZ(d.geom)),
               count(*) FILTER (WHERE r.id IS NULL)
        FROM trail_track_3d d
        LEFT JOIN trail_track_route r USING (track_id, route_no)
        """
    ).fetchone()
    assert without_z == 0
    assert orphans == 0


def test_places_have_a_weather_link(db):
    """build_weather_links: the nearest NIWA widget for each track, hut and campsite."""
    for table in ("trail_tracks", "trail_huts", "trail_campsites"):
        missing = db.execute(
            f"SELECT count(*) FROM {table} WHERE niwa_weather_url IS NULL"
        ).fetchone()[0]
        assert missing == 0, table


@pytest.mark.needs_data
def test_geometry_is_wgs84_and_inside_nz(db):
    """Stored as longitude/latitude (EPSG:4326), unlike the NZTM school tables."""
    srid, inside = db.execute(
        """
        SELECT min(ST_SRID(geom)),
               bool_and(ST_Within(geom, ST_MakeEnvelope(165, -48, 179, -34, 4326)))
        FROM trail_huts
        """
    ).fetchone()
    assert srid == 4326
    assert inside


@pytest.mark.needs_data
def test_new_rows_get_fresh_ids(db):
    """The id counter must be past the highest id (also after load_from_kiwitrail,
    which keeps the old ids)."""
    top = db.execute("SELECT max(id) FROM trail_tracks").fetchone()[0]
    seq = db.execute("SELECT pg_get_serial_sequence('trail_tracks', 'id')").fetchone()[0]
    last, called = db.execute(f"SELECT last_value, is_called FROM {seq}").fetchone()
    assert (last + 1 if called else last) > top


def test_profile_matches_3d_line(db):
    """The height chart (route profile) and the 3D view show the same points:
    as many heights as 3D points, and the same height at each (0 where unknown)."""
    bad = db.execute(
        """
        SELECT count(*) FROM trail_track_route r
        JOIN trail_track_3d d USING (track_id, route_no)
        WHERE cardinality(r.elevation_profile) <> ST_NPoints(d.geom)
           OR r.length_m <> d.length_m
           OR (SELECT array_agg(ST_Z(p.geom)::integer ORDER BY p.path)
               FROM ST_DumpPoints(d.geom) p)
              <> (SELECT array_agg(COALESCE(h, 0) ORDER BY i)
                  FROM unnest(r.elevation_profile) WITH ORDINALITY AS u(h, i))
        """
    ).fetchone()[0]
    assert bad == 0


@pytest.mark.needs_data
def test_heights_are_plausible(db):
    """NZ goes from sea level to Aoraki/Mount Cook (3,724 m)."""
    low, high = db.execute("SELECT min(elev_min), max(elev_max) FROM trail_track_route").fetchone()
    assert -10 <= low and high <= 3724


@pytest.mark.needs_data
def test_sources_are_recorded(db):
    """Each import records its source (name, publisher, licence) for the credits."""
    keys = {
        "doc_walking_experiences", "doc_tracks_eam", "doc_huts", "doc_campsites",
        "linz_gazetteer", "osm_facilities", "stats_regional_council", "linz_dem_8m",
        "niwa_weather",
    }  # fmt: skip
    found = {r[0] for r in db.execute(
        "SELECT key FROM meta_data_sources WHERE key = ANY(%s)", (list(keys),)
    )}  # fmt: skip
    assert found == keys


# ---------- DOC pages (etl.trails.fetch_doc_pages -> parse_doc_pages -> load_doc_pages) ----------

ITEM_TABLES = ["trail_tracks", "trail_huts", "trail_campsites"]


def test_sql_and_python_find_the_same_doc_link_id(db):
    """The database joins items to pages with trail_doc_link_id(); the fetcher names
    files with link_id(). If the two rules differ, pages are saved but never found."""
    from etl.trails.fetch_doc_pages import link_id

    urls = [
        r[0]
        for table in ITEM_TABLES
        for r in db.execute(
            f"SELECT source_page_url FROM {table} WHERE source_page_url IS NOT NULL"
        )
    ]
    urls += [
        " https://www.doc.govt.nz/link/000A09C6DFDE4DFEBA62AF4C7E6045ED.aspx ",
        "https://www.doc.govt.nz/parks-and-recreation/",
        "https://example.com/link/000a09c6dfde4dfeba62af4c7e6045ed.aspx",
    ]
    sql = db.execute("SELECT u, trail_doc_link_id(u) FROM unnest(%s::text[]) u", (urls,)).fetchall()
    assert all(sql_id == link_id(url) for url, sql_id in sql)


@pytest.mark.parametrize("table", ITEM_TABLES)
def test_almost_every_item_has_its_doc_page(db, table):
    """A few links are dead on DOC's side (404); more than that means a half load."""
    total, with_page = db.execute(
        f"""
        SELECT count(*), count(p.link_id) FROM {table} x
        LEFT JOIN trail_doc_pages p ON p.link_id = trail_doc_link_id(x.source_page_url)
        """
    ).fetchone()
    assert with_page >= 0.98 * total, f"{with_page} of {total}"


def test_doc_pages_have_a_name_and_the_right_type(db):
    rows = db.execute(
        """
        SELECT count(*) FILTER (WHERE name IS NULL),
               count(*) FILTER (WHERE page_type = 'other')
        FROM trail_doc_pages
        """
    ).fetchone()
    assert rows[0] == 0
    assert rows[1] <= 5  # e.g. the "Te Urewera hut removals" page 10 huts link to


def test_doc_photos_are_numbered_from_the_hero(db):
    """Positions 0, 1, 2... with no gaps: 0 is the hero (first in the carousel)."""
    bad = db.execute(
        """
        SELECT count(*) FROM (
            SELECT link_id FROM trail_doc_photos
            GROUP BY link_id HAVING min(position) <> 0 OR max(position) <> count(*) - 1
        ) x
        """
    ).fetchone()[0]
    assert bad == 0


# ---------- Track time and length ranges (build_track_ranges) ----------


def test_most_track_times_are_read(db):
    """~98% of DOC's time texts can be read (2026-12-27); much less means a broken rule."""
    with_text, read = db.execute(
        """
        SELECT count(*) FILTER (WHERE completion_time ~ '\\d'),
               count(*) FILTER (WHERE time_min_minutes IS NOT NULL)
        FROM trail_tracks
        """
    ).fetchone()
    assert read >= 0.95 * with_text


def test_every_track_with_routes_has_a_length_range(db):
    missing = db.execute(
        """
        SELECT count(*) FROM trail_tracks t
        WHERE length_min_m IS NULL
          AND EXISTS (SELECT 1 FROM trail_track_route r WHERE r.track_id = t.id)
        """
    ).fetchone()[0]
    assert missing == 0


@pytest.mark.needs_data
def test_a_network_of_short_walks_keeps_its_short_walk(db):
    """Urupukapuka Island: 36 routes, 11.6 km in all. A family filtering "under 5 km"
    must still find it, so min is a short walk, max is everything."""
    low, high = db.execute(
        "SELECT length_min_m, length_max_m FROM trail_tracks WHERE name = 'Urupukapuka Island Walk'"
    ).fetchone()
    assert low < 1000 and 11000 < high < 12500


# ---------- Stable item keys (migration 015, step 12b-1) ----------

KEY_OF = {
    "trail_tracks": "trail_item_key('track', source_page_url, NULL)",
    "trail_huts": "trail_item_key('hut', source_page_url, asset_id)",
    "trail_campsites": "trail_item_key('campsite', source_page_url, asset_id)",
}


@pytest.mark.parametrize(("table", "key"), KEY_OF.items())
def test_every_item_has_its_own_key(db, table, key):
    """Users' comments, ratings and saves point to (type, key): a missing or shared
    key would lose them or show them on the wrong item."""
    total, with_key, distinct = db.execute(
        f"SELECT count(*), count({key}), count(DISTINCT {key}) FROM {table}"
    ).fetchone()
    assert total == with_key == distinct


BREAK_A_KEY = [
    # a track without a DOC short link has no key
    ("UPDATE trail_tracks SET source_page_url = 'https://www.doc.govt.nz/parks/'"
     " WHERE id = (SELECT min(id) FROM trail_tracks)", psycopg.errors.CheckViolation),
    # two tracks with the same link id (a leading space: other text, same link id)
    ("UPDATE trail_tracks SET source_page_url = (SELECT ' ' || source_page_url"
     " FROM trail_tracks ORDER BY id LIMIT 1)"
     " WHERE id = (SELECT max(id) FROM trail_tracks)", psycopg.errors.UniqueViolation),
    ("UPDATE trail_huts SET asset_id = NULL WHERE id = (SELECT min(id) FROM trail_huts)",
     psycopg.errors.NotNullViolation),
    ("UPDATE trail_campsites SET asset_id = (SELECT min(asset_id) FROM trail_campsites)"
     " WHERE id = (SELECT max(id) FROM trail_campsites)", psycopg.errors.UniqueViolation),
]  # fmt: skip


@pytest.mark.needs_data
@pytest.mark.parametrize(("sql", "error"), BREAK_A_KEY)
def test_the_database_refuses_a_broken_key(db, sql, error):
    """So an import with bad keys fails (and keeps the old rows) instead of loading.
    Each try is rolled back."""
    with pytest.raises(error), db.transaction():
        db.execute(sql)
