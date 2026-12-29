-- Cards and markers: use any DOC photo we may show, not only the hero (2026-12-29).
--
-- Migration 022 hid DOC's card thumbnail when the page's hero photo is "©" or has
-- an unknown licence. Some of those pages have other photos we may show, and some
-- items have no DOC thumbnail at all although their page has a usable photo. Now
-- the card photo is, in this order:
--   1. DOC's thumbnail, when the page's hero photo may be shown (as in 022);
--   2. else the page's first photo we may show, as DOC's small copy
--      (/thumbs/large/contentassets/... or /thumbs/large/globalassets/..., ~10 KB,
--      the size of DOC's own card thumbnails; checked on both folders). Not "no
--      derivatives" (ND) photos: cards crop their photo;
--   3. else the best external photo (Wikimedia Commons, migration 019);
--   4. else NULL (DOC's grey "no photo" picture is passed on as before).

CREATE OR REPLACE FUNCTION trail_card_thumbnail(
    item_type text, item_key text, doc_thumbnail text, link_id text, non_commercial boolean
)
RETURNS text
LANGUAGE sql STABLE PARALLEL SAFE
AS $$
    SELECT CASE
        WHEN doc_thumbnail IS NOT NULL
             AND doc_thumbnail NOT LIKE '%/no-photo/%'
             AND EXISTS (
                 SELECT 1 FROM trail_doc_photos p
                 WHERE p.link_id = $4 AND p.position = 0
                   AND trail_photo_may_show(p.licence, $5))
            THEN doc_thumbnail
        ELSE COALESCE(
            (SELECT regexp_replace(p.url,
                        '^https://www\.doc\.govt\.nz/(contentassets|globalassets)/',
                        'https://www.doc.govt.nz/thumbs/large/\1/')
             FROM trail_doc_photos p
             WHERE p.link_id = $4
               AND trail_photo_may_show(p.licence, $5)
               AND p.licence NOT LIKE '%-nd%'
               AND p.url ~ '^https://www\.doc\.govt\.nz/(contentassets|globalassets)/'
             ORDER BY p.position LIMIT 1),
            (SELECT e.image_url FROM trail_external_photos e
             WHERE e.item_type = $1 AND e.item_key = $2
             ORDER BY e.position LIMIT 1),
            CASE WHEN doc_thumbnail LIKE '%/no-photo/%' THEN doc_thumbnail END)
    END
$$;
