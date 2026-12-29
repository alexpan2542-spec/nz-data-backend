-- Cards and markers stop showing photos we may not show (decided 2026-12-29).
--
-- DOC's card thumbnail (/thumbs/large/link/...) is a small copy of the page's hero
-- photo (trail_doc_photos position 0). About 30% of those heroes are "©" (needs the
-- owner's permission) or have no licence we can read, so the cards showed photos
-- the detail page already hid. Now the card follows the same rule as the detail page:
--   * DOC's thumbnail only when the page's hero photo may be shown;
--   * otherwise the best external photo (Wikimedia Commons, migration 019), if any;
--   * otherwise NULL (the app shows its own "no photo" icon). DOC's grey "no photo"
--     picture is still passed on as before.
-- A thumbnail with no hero row to check (no photos parsed from its page) is hidden:
-- we can't tell its licence.
--
-- One licence rule for the cards and the detail page: trail_photo_may_show().

CREATE FUNCTION trail_photo_may_show(licence text, non_commercial boolean)
RETURNS boolean
LANGUAGE sql IMMUTABLE PARALLEL SAFE
RETURN licence IN ('doc', 'cc0')
    OR (licence LIKE 'cc-by%' AND (non_commercial OR licence NOT LIKE '%-nc%'));

DROP FUNCTION trail_card_thumbnail(text, text, text);

CREATE FUNCTION trail_card_thumbnail(
    item_type text, item_key text, doc_thumbnail text, link_id text, non_commercial boolean
)
RETURNS text
LANGUAGE sql STABLE PARALLEL SAFE
AS $$
    SELECT CASE
        -- DOC's photo, and its hero may be shown
        WHEN doc_thumbnail IS NOT NULL
             AND doc_thumbnail NOT LIKE '%/no-photo/%'
             AND EXISTS (
                 SELECT 1 FROM trail_doc_photos p
                 WHERE p.link_id = $4 AND p.position = 0
                   AND trail_photo_may_show(p.licence, $5))
            THEN doc_thumbnail
        -- No photo we may show from DOC: an external one, else nothing
        ELSE COALESCE(
            (SELECT e.image_url FROM trail_external_photos e
             WHERE e.item_type = $1 AND e.item_key = $2
             ORDER BY e.position LIMIT 1),
            CASE WHEN doc_thumbnail LIKE '%/no-photo/%' THEN doc_thumbnail END)
    END
$$;
