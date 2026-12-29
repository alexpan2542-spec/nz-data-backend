"""Photos from Wikimedia Commons where DOC has none we may show (migrations 019, 020)."""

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


def test_card_thumbnail_only_fills_gaps(db):
    with db.transaction(force_rollback=True):
        insert_photo(db, "hut", FAKE_KEY)
        thumb = "SELECT trail_card_thumbnail('hut', %s, %s)"
        # DOC has no photo (NULL or its grey picture): the external photo
        assert db.execute(thumb, (FAKE_KEY, None)).fetchone()[0] == IMAGE
        assert db.execute(thumb, (FAKE_KEY, NO_PHOTO)).fetchone()[0] == IMAGE
        # DOC has a photo: never replaced
        assert db.execute(thumb, (FAKE_KEY, DOC_THUMB)).fetchone()[0] == DOC_THUMB
        # no external photo: DOC's value as it was
        assert db.execute(thumb, ("123", NO_PHOTO)).fetchone()[0] == NO_PHOTO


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


def test_detail_keeps_doc_photos_first(client):
    # Pudding Hill Track (id 1) is a normal DOC item: no Commons photos mixed in
    item = client.get("/api/trails/items/track/1").json()
    assert all(p["source"] == "doc" for p in item["photos"])
