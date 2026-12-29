-- KiwiTrail search: better typo matches (step 11 follow-up, 2026-12-24).
--
-- fuzzystrmatch gives levenshtein(): the edit distance, i.e. how many letters must
-- be changed, added or removed to turn one word into another
-- ("rutorua" -> "rotorua" = 1). Trigrams alone miss short words with a wrong letter
-- near the start: one wrong letter changes 3 of the 8 trigrams of "rotorua", so
-- its score is only 0.5. The typo search now collects candidates with trigrams
-- (fast, with the index) and ranks them by edit distance (like a person would).
-- A trusted extension: the database owner can create it.
CREATE EXTENSION IF NOT EXISTS fuzzystrmatch;
