-- KiwiTrail search (step 11): one table with every name the search box can find
-- (tracks, huts, campsites, regions, districts, suburbs and LINZ place names),
-- filled by etl/trails/build_search_index.py.
--
-- pg_trgm: trigram matching (typo-tolerant "fuzzy" search, and fast LIKE '%...%').
-- unaccent: removes macrons, so "Taupo" finds "Taupō".
-- Both are "trusted" extensions: the database owner can create them (no superuser).
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS unaccent;

-- The one rule that turns a name (or what the user typed) into searchable text:
--   "Aoraki/Mt Cook"  -> "aoraki mount cook"
--   "Roy's Peak"      -> "roys peak"
--   "Taupō"           -> "taupo"
-- Used by the table below AND by the search query, so both sides always match.
-- IMMUTABLE (needed for a generated column) is safe because the unaccent dictionary
-- is named explicitly and never changes.
CREATE FUNCTION trail_normalize_name(name text) RETURNS text
LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE
AS $$
    SELECT trim(
        regexp_replace(                                     -- short forms
        regexp_replace(
        regexp_replace(                                     -- other signs -> space
        regexp_replace(                                     -- apostrophes go
            lower(public.unaccent('public.unaccent'::regdictionary, name)),
            '[''’`]', '', 'g'),
            '[^a-z0-9]+', ' ', 'g'),
            '\mmt\M', 'mount', 'g'),
            '\mpt\M', 'point', 'g')
    )
$$;

CREATE TABLE trail_search_index (
    id          integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    -- What a click does: 'item' (track, hut, campsite) opens it on the map;
    -- 'place' moves the map there and lists the items nearby.
    kind        text NOT NULL CHECK (kind IN ('item', 'place')),
    -- track, hut, campsite, region, district, suburb, or a LINZ feature type
    -- in snake_case (national_park, peak, lake, stream, ...)
    type        text NOT NULL,
    label       text NOT NULL,           -- shown to the user: "Hut", "National Park"
    ref_id      integer NOT NULL,        -- the id in its own table (trail_tracks, ...)
    name        text NOT NULL,           -- as shown, with macrons
    search_name text NOT NULL GENERATED ALWAYS AS (trail_normalize_name(name)) STORED,
    context     text,                    -- where it is: the region, or a suburb's city
    weight      smallint NOT NULL,       -- importance: 100 region ... 20 stream
    point       geometry(Point, 4326) NOT NULL,   -- where the map goes
    bbox        double precision[],      -- [w, s, e, n] for areas and tracks: fit the map
    UNIQUE (type, ref_id)
);

-- "Starts with" (LIKE 'tong%')
CREATE INDEX trail_search_index_prefix_idx
    ON trail_search_index (search_name text_pattern_ops);
-- "A word starts with" (LIKE '% tong%') and typos (word similarity)
CREATE INDEX trail_search_index_trgm_idx
    ON trail_search_index USING gin (search_name gin_trgm_ops);
CREATE INDEX trail_search_index_point_idx ON trail_search_index USING gist (point);
CREATE INDEX trail_search_index_kind_type_idx ON trail_search_index (kind, type);
