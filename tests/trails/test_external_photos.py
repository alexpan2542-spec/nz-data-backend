"""Photos from Wikimedia Commons where DOC has none we may show (migrations 019, 020, 022, 023)."""

import pytest

from app.trails.router import commons_licence

# A key no real item has (the CHECK allows up to 18 digits): test rows can't clash
FAKE_KEY = "999999999999999999"
IMAGE = "https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/X.jpg/640px-X.jpg"
PAGE = "https://commons.wikimedia.org/wiki/File:X.jpg"
DOC_THUMB = "https://www.doc.govt.nz/thumbs/large/link/0123.jpg"
NO_PHOTO = "https://www.doc.govt.nz/images/no-photo/no-photo-220x140.jpg"

# Kawatiri Historic Railway Walk: its DOC page has only a "©" photo
KAWATIRI_ID = 1151


@pytest.mark.parametrize(
    ("name", "code", "url"),
    [
        ("CC BY-SA 4.0", "cc-by-sa-4.0", "https://creativecommons.org/licenses/by-sa/4.0/"),
        ("CC BY 2.0", "cc-by-2.0", "https://creativecommons.org/licenses/by/2.0/"),
        ("CC BY-SA 3.0 de", "cc-by-sa-3.0", "https://creativecommons.org/licenses/by-sa/3.0/"),
        ("CC0", "cc0", "https://creativecommons.org/publicdomain/zero/1.0/"),
        ("Public domain", "public-domain", None),
    ],
)
def test_commons_licence(name, code, url):
    assert commons_licence(name) == (code, url)


def insert_photo(db, item_type, key, position=0):
    db.execute(
        """INSERT INTO trail_external_photos
               (item_type, item_key, position, source, title, image_url, page_url,
                author, licence, distance_m, shared_words)
           VALUES (%s, %s, %s, 'commons', 'X.jpg', %s, %s, 'A. Walker', 'CC BY-SA 4.0',
                   120, '{kawatiri}')""",
        (item_type, key, position, IMAGE, PAGE),
    )


def hero_link(db, licence_sql: str) -> str:
    """A DOC page whose hero photo (position 0) has a licence matching the SQL."""
    return db.execute(
        f"SELECT link_id FROM trail_doc_photos WHERE position = 0 AND {licence_sql}"
        " ORDER BY link_id LIMIT 1"
    ).fetchone()[0]


THUMB = "SELECT trail_card_thumbnail('hut', %s, %s, %s, %s)"


@pytest.mark.needs_data
def test_card_thumbnail_fills_gaps(db):
    doc_hero = hero_link(db, "licence = 'doc'")
    no_page = "0" * 32  # no DOC page, so no DOC photo to fall back on
    with db.transaction(force_rollback=True):
        insert_photo(db, "hut", FAKE_KEY)
        # DOC has no photo (NULL or its grey picture): the external photo
        assert db.execute(THUMB, (FAKE_KEY, None, no_page, True)).fetchone()[0] == IMAGE
        assert db.execute(THUMB, (FAKE_KEY, NO_PHOTO, no_page, True)).fetchone()[0] == IMAGE
        # DOC has a photo we may show: never replaced
        assert db.execute(THUMB, (FAKE_KEY, DOC_THUMB, doc_hero, True)).fetchone()[0] == DOC_THUMB
        # no external photo: DOC's grey picture as it was
        assert db.execute(THUMB, ("123", NO_PHOTO, no_page, True)).fetchone()[0] == NO_PHOTO


# Pages where no photo at all may be shown (so the card has no DOC photo to fall back on)
ONLY_BAD = (
    " AND NOT EXISTS (SELECT 1 FROM trail_doc_photos q WHERE q.link_id ="
    " trail_doc_photos.link_id AND trail_photo_may_show(q.licence, true))"
)


@pytest.mark.needs_data
def test_card_thumbnail_hides_photos_we_may_not_show(db):
    """Migrations 022, 023: the card follows the licences of the page's photos."""
    copyright_only = hero_link(db, "licence = 'copyright'" + ONLY_BAD)
    unknown_only = hero_link(db, "licence = 'unknown'" + ONLY_BAD)
    nc_hero = hero_link(db, "licence LIKE 'cc-by-nc%'")
    no_photos = "0" * 32  # no page has this link id, so no photo to check
    for link in (copyright_only, unknown_only, no_photos):
        # hidden; nothing else to show
        assert db.execute(THUMB, ("123", DOC_THUMB, link, True)).fetchone()[0] is None
    # NC: only while non-commercial photos are allowed
    assert db.execute(THUMB, ("123", DOC_THUMB, nc_hero, True)).fetchone()[0] == DOC_THUMB
    assert db.execute(THUMB, ("123", DOC_THUMB, nc_hero, False)).fetchone()[0] != DOC_THUMB
    with db.transaction(force_rollback=True):
        insert_photo(db, "hut", FAKE_KEY)
        # a hidden DOC photo makes room for the external one
        got = db.execute(THUMB, (FAKE_KEY, DOC_THUMB, copyright_only, True)).fetchone()[0]
        assert got == IMAGE


@pytest.mark.needs_data
def test_card_thumbnail_uses_another_doc_photo(db):
    """Migration 023: © hero, but a later photo on the page may be shown: the card
    gets DOC's small copy of that photo (before any external photo)."""
    link, url = db.execute(
        """SELECT p.link_id, p.url FROM trail_doc_photos p
           WHERE p.position > 0 AND p.licence = 'doc'
             AND p.url LIKE 'https://www.doc.govt.nz/contentassets/%'
             AND EXISTS (SELECT 1 FROM trail_doc_photos h WHERE h.link_id = p.link_id
                         AND h.position = 0 AND h.licence = 'copyright')
             AND NOT EXISTS (SELECT 1 FROM trail_doc_photos e WHERE e.link_id = p.link_id
                             AND e.position < p.position AND e.position > 0
                             AND trail_photo_may_show(e.licence, true))
           ORDER BY p.link_id LIMIT 1"""
    ).fetchone()
    small = url.replace("/contentassets/", "/thumbs/large/contentassets/", 1)
    with db.transaction(force_rollback=True):
        insert_photo(db, "hut", FAKE_KEY)
        for doc_value in (DOC_THUMB, None, NO_PHOTO):
            got = db.execute(THUMB, (FAKE_KEY, doc_value, link, True)).fetchone()[0]
            assert got == small


@pytest.mark.needs_data
def test_cards_and_markers_never_show_copyright_heroes(client, db):
    # DOC thumbnails of items whose hero photo is © or has an unknown licence
    hidden = {
        row[0]
        for row in db.execute(
            """SELECT x.thumbnail_url
               FROM (SELECT thumbnail_url, source_page_url FROM trail_tracks
                     UNION ALL SELECT thumbnail_url, source_page_url FROM trail_huts
                     UNION ALL SELECT thumbnail_url, source_page_url FROM trail_campsites) x
               JOIN trail_doc_photos p
                 ON p.link_id = trail_doc_link_id(x.source_page_url) AND p.position = 0
               WHERE p.licence IN ('copyright', 'unknown')
                 AND x.thumbnail_url LIKE '%/thumbs/%'"""
        )
    }
    assert len(hidden) > 100  # the test checks something real
    nz = "166,-47.5,179,-34"
    markers = client.get("/api/trails/markers", params={"bbox": nz}).json()
    thumbs = {m["thumbnail_url"] for m in markers}
    assert not thumbs & hidden
    assert any(t and "/thumbs/" in t for t in thumbs)  # allowed DOC photos stay
    items = client.get("/api/trails/items", params={"bbox": nz, "page_size": 100}).json()
    assert not {i["thumbnail_url"] for i in items["items"]} & hidden
    # the detail page's card photo too: Kawatiri's only DOC photo is ©
    detail = client.get(f"/api/trails/items/track/{KAWATIRI_ID}").json()
    assert detail["thumbnail_url"] not in hidden


@pytest.mark.needs_data
def test_detail_shows_commons_photos_when_doc_has_none(client, db):
    key = client.get(f"/api/trails/items/track/{KAWATIRI_ID}").json()["key"]
    # A committed row (the API has its own connection), at a position no import
    # uses, removed again whatever happens
    position = 99
    try:
        insert_photo(db, "track", key, position)
        db.commit()
        item = client.get(f"/api/trails/items/track/{KAWATIRI_ID}").json()
        photo = next(p for p in item["photos"] if p["source_url"] == PAGE)
        assert photo["source"] == "commons"
        assert photo["credit"] == "A. Walker"
        assert photo["licence"] == "cc-by-sa-4.0" and photo["licence_name"] == "CC BY-SA 4.0"
        assert photo["display_url"].endswith("/960px-X.jpg")
        # the DOC page's own photo list stays DOC-only (its © photo is never sent)
        assert all(p["source"] == "doc" for p in item["doc"]["photos"])
    finally:
        db.rollback()
        db.execute(
            "DELETE FROM trail_external_photos WHERE item_type = 'track' AND item_key = %s"
            " AND position = %s",
            (key, position),
        )
        db.commit()


@pytest.mark.needs_data
def test_detail_keeps_doc_photos_first(client):
    # Pudding Hill Track (id 1) is a normal DOC item: no Commons photos mixed in
    item = client.get("/api/trails/items/track/1").json()
    assert all(p["source"] == "doc" for p in item["photos"])
