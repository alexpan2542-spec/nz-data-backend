-- Campsite dogs: a category instead of a yes/no.
--
-- DOC's dogsAllowed is a sentence, not yes/no: "No dogs. <a href=...>",
-- "Dogs on a leash only. ...", "Dogs with a DOC permit only. ...",
-- "Dogs allowed. ...". The old import only accepted "yes"/"true", so every
-- campsite got dogs_allowed = false. Now:
--   dogs       none | leash | permit | allowed, or NULL (empty, "Not Applicable",
--              or a sentence we do not know yet)
--   dogs_note  DOC's whole text (it has details and a link), for the detail card
-- import_campsites fills both; re-run it after this migration.

ALTER TABLE trail_campsites DROP COLUMN dogs_allowed;

ALTER TABLE trail_campsites
    ADD COLUMN dogs text CHECK (dogs IN ('none', 'leash', 'permit', 'allowed')),
    ADD COLUMN dogs_note text;

CREATE INDEX trail_campsites_dogs_idx ON trail_campsites (dogs);

-- DOC's dog sentence -> a category. Only the start of the text decides
-- (the rest is details and a link). The order matters: "permit" before
-- "allowed", because a permit sentence may also say "allowed".
CREATE FUNCTION trail_dogs_category(note text) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE
RETURN CASE
    WHEN note ~* '^\s*no dogs'                       THEN 'none'
    WHEN note ~* '^\s*dogs on a (leash|lead)'        THEN 'leash'
    WHEN note ~* '^\s*dogs with a (doc )?permit'     THEN 'permit'
    WHEN note ~* '^\s*dogs (are )?allowed'           THEN 'allowed'
END;
