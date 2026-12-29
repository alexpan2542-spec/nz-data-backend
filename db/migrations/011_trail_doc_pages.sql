-- DOC pages for the KiwiTrail detail page (step 3 of the DOC pages import, PLAN.md).
--
-- etl.trails.fetch_doc_pages saves each track, hut and campsite page from
-- doc.govt.nz; etl.trails.parse_doc_pages reads them; etl.trails.load_doc_pages
-- fills these tables (all rows replaced on each load).
--
-- One row per DOC PAGE, keyed by DOC's link id (the 32 hex characters in
-- source_page_url, https://www.doc.govt.nz/link/<id>.aspx), not by our item id:
--   * a few items share a page (10 huts have the same link): stored once;
--   * rebuild_all gives tracks, huts and campsites new ids; the link id stays.
-- An item finds its page with trail_doc_link_id(source_page_url) = link_id.
--
-- The nested parts (facts, sections, ...) are JSONB: the detail page always
-- reads them together, never searches inside them, and their shape differs
-- between tracks, huts and campsites. Their shape is checked in Python
-- (Pydantic, DocPage in parse_doc_pages.py) before loading.
-- Photos have their own table: each has a licence, and the API must filter on it.

CREATE TABLE trail_doc_pages (
    link_id      text PRIMARY KEY CHECK (link_id ~ '^[0-9a-f]{32}$'),
    url          text,                    -- the real page (where the link leads)
    doc_type     text,                    -- DOC's page type: 'HutProfilePage'
    page_type    text NOT NULL CHECK (page_type IN ('track', 'hut', 'campsite', 'other')),
    name         text,
    place        text,                    -- 'Tongariro National Park'
    region       text,                    -- 'Central North Island'
    intro        text,
    booking_url  text,
    alerts_guid  text,                    -- DOC's id for live alerts (not on the page)
    key_facts    jsonb NOT NULL DEFAULT '[]',  -- [{label, icon, category, text, items}]
    highlights   jsonb NOT NULL DEFAULT '[]',  -- ["Active volcanic landscape", ...]
    notices      jsonb NOT NULL DEFAULT '[]',  -- [{title, blocks}]
    sections     jsonb NOT NULL DEFAULT '[]',  -- [{title, blocks: [{kind, text, items, url}]}]
    related      jsonb NOT NULL DEFAULT '[]',  -- [{group, title, url, place, intro, facts, thumbnail_url}]
    contact      jsonb,                        -- {name, phone, hours_url}
    fetched_at   timestamptz,             -- when our copy was taken from DOC
    loaded_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE trail_doc_photos (
    link_id      text NOT NULL REFERENCES trail_doc_pages ON DELETE CASCADE,
    position     smallint NOT NULL CHECK (position >= 0),  -- 0 = the hero photo
    url          text NOT NULL,           -- the original file on doc.govt.nz
    alt          text,
    caption      text,
    credit       text,                    -- 'Jessica VanFleteren / DOC', 'Ben Naley'
    -- doc | cc-<code>-<version> (cc-by-4.0, cc-by-nc-2.0 ...) | cc0 | copyright | unknown
    licence      text NOT NULL CHECK (licence ~ '^(doc|copyright|unknown|cc0|cc-by(-(nc|sa|nd))*-\d\.\d)$'),
    licence_url  text,
    PRIMARY KEY (link_id, position)
);

-- 'https://www.doc.govt.nz/link/000A09C6....aspx' -> '000a09c6...'; NULL if the
-- URL is not a DOC short link. The same rule as link_id() in fetch_doc_pages.py.
CREATE FUNCTION trail_doc_link_id(source_page_url text) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE
RETURN lower(substring(
    trim(source_page_url) FROM '^https://www\.doc\.govt\.nz/link/([0-9A-Fa-f]{32})\.aspx$'
));
