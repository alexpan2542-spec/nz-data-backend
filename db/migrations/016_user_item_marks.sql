-- KiwiTrail: a user's "save" (want to do it) and "completed" (done it) marks on a
-- track, hut or campsite (PLAN.md, step 12b-2).
--
-- The item is (item_type, item_key), its stable key from migration 015, not its id
-- (rebuild_all gives new ids). No foreign key to the trail_* tables on purpose: a
-- rebuild empties them, and that must not delete anyone's marks. A mark whose item
-- DOC removed stays here but is not shown.
--
-- One table for both marks: they work the same way (on or off, private to the user).

CREATE TABLE user_item_marks (
    user_id    bigint NOT NULL REFERENCES user_accounts (id) ON DELETE CASCADE,
    item_type  text NOT NULL CHECK (item_type IN ('track', 'hut', 'campsite')),
    item_key   text NOT NULL CHECK (item_key ~ '^([0-9a-f]{32}|[0-9]{1,18})$'),
    mark       text NOT NULL CHECK (mark IN ('save', 'completed')),
    created_at timestamptz NOT NULL DEFAULT now(),
    -- a mark is on or off: marking twice changes nothing
    PRIMARY KEY (user_id, item_type, item_key, mark)
);

-- "How many people completed this?" (the public counts, step 12b-5)
CREATE INDEX user_item_marks_item ON user_item_marks (item_type, item_key, mark);
