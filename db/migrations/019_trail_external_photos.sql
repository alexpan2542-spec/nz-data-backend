-- KiwiTrail photos from outside DOC (decided 2026-12-29): for tracks, huts and
-- campsites whose DOC page has no photo we may show (only "©" or unknown-licence
-- photos, or none). Source: Wikimedia Commons (free licences, credit required).
--
-- Links only: the photos stay on the source's server (no files stored here).
-- Every row keeps what a credit needs: the author, the licence and a link back to
-- the photo's own page.
--
-- The item is (item_type, item_key), its stable key (migration 015), with no
-- foreign key: a data rebuild keeps these rows. Filled by
-- etl/trails/commons_dry_run.py --save, which replaces all rows of its source.

CREATE TABLE trail_external_photos (
    item_type    text NOT NULL CHECK (item_type IN ('track', 'hut', 'campsite')),
    item_key     text NOT NULL CHECK (item_key ~ '^([0-9a-f]{32}|[0-9]{1,18})$'),
    position     smallint NOT NULL CHECK (position >= 0),  -- 0 = the best one
    source       text NOT NULL CHECK (source IN ('commons')),
    title        text NOT NULL,
    image_url    text NOT NULL CHECK (image_url LIKE 'https://%'),  -- a 640 px copy
    page_url     text NOT NULL CHECK (page_url LIKE 'https://%'),   -- the photo's page
    author       text,
    licence      text NOT NULL,  -- as the source writes it: "CC BY-SA 4.0", "Public domain"
    distance_m   integer NOT NULL CHECK (distance_m >= 0),  -- from the track line / point
    shared_words text[] NOT NULL DEFAULT '{}',  -- words its title shares with the item's name
    PRIMARY KEY (item_type, item_key, position)
);
