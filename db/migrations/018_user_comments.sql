-- KiwiTrail comments on a track, hut or campsite (PLAN.md, step 12b-4; decided
-- 2026-12-29: shown in a "Comments" tab of the detail page, no replies).
--
-- Public: everyone can read them (with the author's name and photo, never the
-- email). Only the author can edit or delete one. Plain text, 1-1000 characters.
--
-- The item is (item_type, item_key), its stable key (migration 015), with no
-- foreign key to the trail_* tables: a rebuild can't delete comments, and the
-- comments of an item DOC removed are kept but not shown.

CREATE TABLE user_comments (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id    bigint NOT NULL REFERENCES user_accounts (id) ON DELETE CASCADE,
    item_type  text NOT NULL CHECK (item_type IN ('track', 'hut', 'campsite')),
    item_key   text NOT NULL CHECK (item_key ~ '^([0-9a-f]{32}|[0-9]{1,18})$'),
    body       text NOT NULL CHECK (char_length(body) BETWEEN 1 AND 1000),
    created_at timestamptz NOT NULL DEFAULT now(),
    edited_at  timestamptz  -- NULL = never edited
);

-- An item's comments, newest first, a page at a time ("WHERE id < :before ORDER
-- BY id DESC LIMIT n": the id grows with time, so it's also the page cursor),
-- and the comment counts on the cards
CREATE INDEX user_comments_item ON user_comments (item_type, item_key, id DESC);
-- The spam limit (a user's comments in the last minute) and account deletion
CREATE INDEX user_comments_user ON user_comments (user_id, created_at);
