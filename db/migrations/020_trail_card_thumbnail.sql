-- The photo on an item's card and marker (decided 2026-12-29): DOC's thumbnail, but
-- where DOC has none (NULL, or its grey "no photo" picture) the best external photo
-- (migration 019), if there is one. Else DOC's value as it was (the app shows its
-- own icon for "no photo").
--
-- One function, so the list, the markers and the detail page can't disagree.
-- This only ADDS photos: a DOC thumbnail is never replaced.

CREATE FUNCTION trail_card_thumbnail(item_type text, item_key text, doc_thumbnail text)
RETURNS text
LANGUAGE sql STABLE PARALLEL SAFE
AS $$
    SELECT CASE
        WHEN doc_thumbnail IS NULL OR doc_thumbnail LIKE '%/no-photo/%' THEN
            COALESCE(
                (SELECT e.image_url FROM trail_external_photos e
                 WHERE e.item_type = $1 AND e.item_key = $2
                 ORDER BY e.position LIMIT 1),
                doc_thumbnail)
        ELSE doc_thumbnail
    END
$$;
