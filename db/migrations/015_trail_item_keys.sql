-- A stable key for each track, hut and campsite (PLAN.md, step 12b-1).
--
-- The numeric ids change when etl.trails.rebuild_all reloads the tables (TRUNCATE ...
-- RESTART IDENTITY), so user data (comments, ratings, saves) can't point to them.
-- It points to (item type, item key) instead, where the key comes from DOC and stays
-- the same from one rebuild to the next:
--   track     the DOC short-link id in source_page_url ('c6e4e393...'): DOC's walk
--             layer has no asset id, and its OBJECTID is only a row number
--   hut       asset_id (DOC's asset number)
--   campsite  asset_id
--
-- The keys are required and unique, so an import that breaks this rule fails (and
-- rolls back, keeping the old rows) instead of quietly mixing up users' data.

-- tracks: the unique index replaces the plain one from migration 012 (same lookup)
DROP INDEX trail_tracks_doc_link_idx;
CREATE UNIQUE INDEX trail_tracks_item_key ON trail_tracks (trail_doc_link_id(source_page_url));
ALTER TABLE trail_tracks
    ADD CONSTRAINT trail_tracks_has_item_key CHECK (trail_doc_link_id(source_page_url) IS NOT NULL);

ALTER TABLE trail_huts
    ALTER COLUMN asset_id SET NOT NULL,
    ADD CONSTRAINT trail_huts_asset_id_key UNIQUE (asset_id);

ALTER TABLE trail_campsites
    ALTER COLUMN asset_id SET NOT NULL,
    ADD CONSTRAINT trail_campsites_asset_id_key UNIQUE (asset_id);

-- The key of one row, for any of the three tables: the same rule everywhere (API,
-- ETL, the user tables of step 12b-2).
CREATE FUNCTION trail_item_key(item_type text, source_page_url text, asset_id bigint)
RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE
RETURN CASE item_type
    WHEN 'track' THEN trail_doc_link_id(source_page_url)
    WHEN 'hut' THEN asset_id::text
    WHEN 'campsite' THEN asset_id::text
END;
