-- Indexes for finding items by their DOC page (and pages by URL).
--
-- The detail API turns a DOC page's "related" links ("Tracks to this hut") into our
-- items: page URL -> trail_doc_pages.link_id -> the item whose
-- trail_doc_link_id(source_page_url) is that link id. Without indexes, every lookup
-- ran the link-id regex on all ~2,600 items: 270 ms for 5 links.
--
-- These are EXPRESSION indexes: they store the result of the function for each row.
-- That is allowed because trail_doc_link_id is IMMUTABLE (same input, same output).
-- A query uses them when it writes exactly the same expression.

CREATE INDEX trail_tracks_doc_link_idx    ON trail_tracks    (trail_doc_link_id(source_page_url));
CREATE INDEX trail_huts_doc_link_idx      ON trail_huts      (trail_doc_link_id(source_page_url));
CREATE INDEX trail_campsites_doc_link_idx ON trail_campsites (trail_doc_link_id(source_page_url));

-- Related links are compared without a trailing slash
CREATE INDEX trail_doc_pages_url_idx ON trail_doc_pages (rtrim(url, '/'));
