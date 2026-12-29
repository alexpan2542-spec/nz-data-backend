-- Time and length RANGES for each track, for the time and length filters
-- (PLAN.md, "KiwiTrail filters: design"). Filled by etl.trails.build_track_ranges.
--
-- A min and a max, not one number: many tracks are a network of walks
-- (Urupukapuka Island: 36 routes, 11.6 km in all, the longest 2 km). A filter
-- matches when the ranges OVERLAP ("can I do a walk under 5 km here?"), so a
-- family still finds the short walks on a long track.
--
--   time_*_minutes  read from DOC's completion_time text ("1 hr 30 min - 2 hr"
--                   -> 90..120; a day = 1440, like the "Multi-day" chip).
--                   NULL when the text can't be read safely (e.g. a time per
--                   season): such a track only shows when no time filter is on.
--   length_*_m      from the track's routes: min = the shortest route that is
--                   not a tiny connector (< 300 m), max = all routes together.

ALTER TABLE trail_tracks
    ADD COLUMN time_min_minutes  integer CHECK (time_min_minutes > 0),
    ADD COLUMN time_max_minutes  integer CHECK (time_max_minutes >= time_min_minutes),
    ADD COLUMN length_min_m      integer CHECK (length_min_m > 0),
    ADD COLUMN length_max_m      integer CHECK (length_max_m >= length_min_m);
