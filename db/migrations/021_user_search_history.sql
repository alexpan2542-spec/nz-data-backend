-- NZ Schools & Suburbs: a signed-in user's recent searches (the places and
-- schools they picked in the search box), shown when they click the empty box.
--
-- `app` says which frontend it belongs to (only 'schools' for now; KiwiTrail
-- could use the same table later). Private: only the user sees it, and it goes
-- with the account (ON DELETE CASCADE).
--
-- The item is (item_type, item_id) as the search index gives it. Those ids are
-- table ids, which a full re-import could change, so the name is saved too: the
-- API only returns a row whose id still has that name (a changed id = the row
-- is quietly left out, never shown as the wrong place).

CREATE TABLE user_search_history (
    user_id     bigint NOT NULL REFERENCES user_accounts (id) ON DELETE CASCADE,
    app         text NOT NULL CHECK (app IN ('schools')),
    item_type   text NOT NULL CHECK (item_type IN ('city', 'suburb', 'school')),
    item_id     integer NOT NULL CHECK (item_id > 0),
    name        text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 200),
    searched_at timestamptz NOT NULL DEFAULT now(),
    -- searching the same place again moves it to the top (one row per item)
    PRIMARY KEY (user_id, app, item_type, item_id)
);

-- "My newest searches" (the list, and keeping only the newest few)
CREATE INDEX user_search_history_recent
    ON user_search_history (user_id, app, searched_at DESC);
