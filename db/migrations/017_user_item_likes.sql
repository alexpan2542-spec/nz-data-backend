-- KiwiTrail likes (PLAN.md, step 12b-3; decided 2026-12-29): the heart on a card is
-- a Twitter-style like, with a public count. Saves and completes stay private.
--
-- A like works like the other marks (on or off, one per user and item), so it is a
-- third kind of mark in user_item_marks. The difference is only who sees it: the
-- number of likes is public (GET /api/trails/counts), who liked is not shown.
-- The index user_item_marks_item (item_type, item_key, mark) makes the counts fast.

ALTER TABLE user_item_marks DROP CONSTRAINT user_item_marks_mark_check;
ALTER TABLE user_item_marks
    ADD CONSTRAINT user_item_marks_mark_check CHECK (mark IN ('save', 'completed', 'like'));
