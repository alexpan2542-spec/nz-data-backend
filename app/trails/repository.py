"""SQL for /api/trails.

PostGIS builds the GeoJSON (ST_AsGeoJSON, json_build_object), so Python only passes
it on. Coordinates keep ST_AsGeoJSON's default of 9 decimals, as the old API did.
"""

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.trails.schemas import ItemFilters


def track_exists(db: Session, track_id: int) -> bool:
    sql = "SELECT EXISTS (SELECT 1 FROM trail_tracks WHERE id = :id)"
    return db.execute(text(sql), {"id": track_id}).scalar_one()


def track_by_id(db: Session, track_id: int) -> RowMapping | None:
    # ST_PointOnSurface: a point ON the line (a line's centroid can be off the track).
    sql = """
        SELECT id, name, introduction,
               ST_Y(ST_PointOnSurface(geom)) AS lat, ST_X(ST_PointOnSurface(geom)) AS lng,
               difficulty, completion_time, thumbnail_url, source_page_url,
               niwa_weather_url AS weather_url,
               json_build_object('type', 'Feature',
                                 'geometry', ST_AsGeoJSON(geom)::json) AS geom_geojson
        FROM trail_tracks
        WHERE id = :id
    """
    return db.execute(text(sql), {"id": track_id}).mappings().first()


def routes_of_track(db: Session, track_id: int) -> list[RowMapping]:
    sql = """
        SELECT id, track_id, name, route_no, length_m, elev_min, elev_max,
               elevation_profile AS elevations,
               json_build_object(
                   'type', 'Feature',
                   'properties', json_build_object('id', id, 'track_id', track_id),
                   'geometry', ST_AsGeoJSON(geom)::json
               ) AS geojson
        FROM trail_track_route
        WHERE track_id = :id
        ORDER BY route_no, id
    """
    return list(db.execute(text(sql), {"id": track_id}).mappings())


def track_3d(db: Session, track_id: int) -> dict:
    """The track's 3D lines (longitude, latitude, height) as one FeatureCollection."""
    sql = """
        SELECT json_build_object(
            'type', 'FeatureCollection',
            'features', COALESCE(json_agg(json_build_object(
                'type', 'Feature',
                'properties', json_build_object(
                    'track_id', track_id, 'route_no', route_no, 'step_m', step_m,
                    'length_m', length_m, 'elev_min', elev_min, 'elev_max', elev_max),
                'geometry', ST_AsGeoJSON(geom)::json
            ) ORDER BY route_no), '[]'::json)
        )
        FROM trail_track_3d
        WHERE track_id = :id
    """
    return db.execute(text(sql), {"id": track_id}).scalar_one()


def regions(db: Session) -> list[RowMapping]:
    sql = """
        SELECT region_code, region_name FROM trail_regional_boundaries
        ORDER BY region_code
    """
    return list(db.execute(text(sql)).mappings())


def region_by_code(db: Session, region_code: str) -> dict | None:
    sql = """
        SELECT json_build_object(
            'type', 'Feature',
            'geometry', ST_AsGeoJSON(geom)::json,
            'properties', json_build_object(
                'region_code', region_code, 'region_name', region_name,
                'land_area', land_area, 'area_sq_km', area_sq_km,
                'shape_length', shape_length)
        )
        FROM trail_regional_boundaries
        WHERE region_code = :code
        LIMIT 1
    """
    return db.execute(text(sql), {"code": region_code}).scalar()


def elevation_tiles(db: Session) -> dict:
    """Outlines of the 8 m elevation tiles: where the height data comes from."""
    sql = """
        SELECT json_build_object(
            'type', 'FeatureCollection',
            'features', COALESCE(json_agg(json_build_object(
                'type', 'Feature',
                'geometry', ST_AsGeoJSON(geom)::json,
                'properties', json_build_object('id', id)
            ) ORDER BY id), '[]'::json)
        )
        FROM trail_nz_8m_dem
        WHERE geom IS NOT NULL
    """
    return db.execute(text(sql)).scalar_one()


# ---------- Search (step 11) ----------
# trail_normalize_name() is the same function that filled search_name (migration 008),
# so what the user types and what is stored are always cleaned the same way.

# row_id: the index row, so the typo search can skip rows already found
SEARCH_COLUMNS = """
    s.id AS row_id, s.kind, s.type, s.label, s.ref_id AS id, s.name, s.context,
    ST_Y(s.point) AS lat, ST_X(s.point) AS lng, s.bbox
"""
# :lat/:lng may be NULL: then `here` is NULL and distance plays no part.
SEARCH_INPUT = """
    WITH q AS (SELECT trail_normalize_name(:q) AS q,
                      ST_SetSRID(ST_MakePoint(:lng, :lat), 4326) AS here)
"""


def search_word_start(
    db: Session, q: str, lat: float | None, lng: float | None, limit: int
) -> list[RowMapping]:
    """Names where a word starts with what was typed ("tong" -> "Tongariro…",
    "cook" -> "Aoraki/Mount Cook"). Most important first (weight); then names that
    start with it; then nearer (in ~100 km steps); then shorter; then nearest."""
    sql = f"""
        {SEARCH_INPUT}
        SELECT {SEARCH_COLUMNS}
        FROM trail_search_index s, q
        WHERE q.q <> ''
          AND (s.search_name LIKE q.q || '%' OR s.search_name LIKE '% ' || q.q || '%')
        ORDER BY s.weight DESC,
                 (s.search_name LIKE q.q || '%') DESC,
                 floor(s.point <-> q.here),
                 length(s.name),
                 s.point <-> q.here,
                 s.id
        LIMIT :limit
    """
    params = {"q": q, "lat": lat, "lng": lng, "limit": limit}
    return list(db.execute(text(sql), params).mappings())


# Typo candidates: names with a trigram word similarity of at least this (the
# default, 0.6, misses "rutorua" -> "Rotorua" at 0.5). The candidates are then
# ranked by edit distance, so a low limit adds few bad matches.
TYPO_CANDIDATE_SIMILARITY = 0.4


def search_typos(
    db: Session, q: str, lat: float | None, lng: float | None, limit: int,
    exclude: list[int],
) -> list[RowMapping]:  # fmt: skip
    """Names that look like what was typed ("rutorua", "tongariro crosing").

    1. Candidates: pg_trgm word similarity (`<%`, uses the trigram index).
    2. `edits`: for each typed word, the fewest letters to change, add or remove to
       get the start of a word in the name (Levenshtein distance), added up.
       "rutorua" -> "rotorua" = 1; "tongariro crosing" -> "tongariro … crossing" = 2.
    3. Order: few enough edits (1 for up to 4 letters, 2 up to 8, else 3) first,
       fewest first; then weight, shorter name, nearest. Candidates with more edits
       follow, by trigram similarity.
    `exclude`: row_ids already found by search_word_start."""
    # SET LOCAL: only for this request's transaction
    db.execute(
        text("SELECT set_config('pg_trgm.word_similarity_threshold', :t, true)"),
        {"t": str(TYPO_CANDIDATE_SIMILARITY)},
    )
    sql = f"""
        {SEARCH_INPUT}
        SELECT {SEARCH_COLUMNS}
        FROM trail_search_index s
        CROSS JOIN q
        CROSS JOIN LATERAL (
            SELECT sum(best) AS edits FROM (
                SELECT min(levenshtein(qw, left(nw, length(qw)))) AS best
                FROM unnest(string_to_array(q.q, ' ')) WITH ORDINALITY AS a(qw, n)
                CROSS JOIN unnest(string_to_array(s.search_name, ' ')) AS b(nw)
                GROUP BY n
            ) per_word
        ) e
        CROSS JOIN LATERAL (
            SELECT CASE WHEN e.edits <= CASE WHEN length(q.q) <= 4 THEN 1
                                             WHEN length(q.q) <= 8 THEN 2
                                             ELSE 3 END
                        THEN e.edits ELSE 99 END AS bucket
        ) b
        WHERE q.q <% s.search_name
          AND s.id <> ALL(:exclude)
        ORDER BY b.bucket,
                 CASE WHEN b.bucket < 99 THEN 1
                      ELSE round(word_similarity(q.q, s.search_name)::numeric, 1) END DESC,
                 s.weight DESC,
                 length(s.name),
                 s.point <-> q.here,
                 s.id
        LIMIT :limit
    """
    params = {"q": q, "lat": lat, "lng": lng, "limit": limit, "exclude": exclude}
    return list(db.execute(text(sql), params).mappings())


# Items: the item rows of the search index (name, region, marker point) joined to
# their own table for the rest. A track is "in the area" when its line is, even if
# its marker point is outside.
ITEMS_FROM = """
    FROM trail_search_index s
    LEFT JOIN trail_tracks t ON s.type = 'track' AND t.id = s.ref_id
    LEFT JOIN trail_huts h ON s.type = 'hut' AND h.id = s.ref_id
    LEFT JOIN trail_campsites c ON s.type = 'campsite' AND c.id = s.ref_id
    CROSS JOIN (SELECT ST_SetSRID(ST_MakePoint(:lng, :lat), 4326) AS here) p
    WHERE s.kind = 'item' AND s.type = ANY(:types)
"""
# The item's stable key (migration 015): it survives a rebuild, the id doesn't
ITEM_KEY_SQL = "trail_item_key(s.type, t.source_page_url, COALESCE(h.asset_id, c.asset_id))"
ITEM_KEY = f"{ITEM_KEY_SQL} AS key"
# The card's photo (migrations 020, 022): DOC's thumbnail when its hero photo may be
# shown, else an external photo, else none. Needs the :non_commercial parameter
# (settings.show_non_commercial_photos).
THUMBNAIL = (
    f"trail_card_thumbnail(s.type, {ITEM_KEY_SQL}, "
    "COALESCE(t.thumbnail_url, h.thumbnail_url, c.thumbnail_url), "
    "trail_doc_link_id(COALESCE(t.source_page_url, h.source_page_url, c.source_page_url)), "
    ":non_commercial) AS thumbnail_url"
)
IN_BBOX = """
    AND ST_Intersects(COALESCE(t.geom, s.point),
                      ST_MakeEnvelope(:min_lng, :min_lat, :max_lng, :max_lat, 4326))
"""
# geography: the radius is in metres (degrees are not the same length everywhere)
IN_CIRCLE = """
    AND ST_DWithin(COALESCE(t.geom, s.point)::geography, p.here::geography, :radius_m)
"""


def filters_sql(filters: ItemFilters) -> tuple[str, dict]:
    """The filter panel's choices -> SQL to add after the area, + its params.
    Only filters that are on add SQL (an empty choice = no filter).

    Each kind's filters are wrapped in "s.type <> kind OR (...)", so a track filter
    never hides a hut or a campsite.

    Time and length are ranges (a track can be 2-3 hr), and a filter chip is a range
    too: they match when they overlap, so a 2-4 hr track is in "1-3 hr" and in
    "3-6 hr". The chip's max is not included ("Under 1 hr" = less than 60 min), so a
    1 hr track is in "1-3 hr" only. A track with no range (its time text could not
    be read) has NULL, and NULL < x is not true: it is hidden while that filter is
    on, and shown when it is off."""
    track: list[str] = []
    params: dict = {}
    if filters.grades:
        # "Advanced, Expert" matches Advanced and Expert
        track.append("string_to_array(t.difficulty, ', ') && CAST(:grades AS text[])")
        params["grades"] = filters.grades
    ranges = [
        ("time_min_minutes", "time_max_minutes", filters.time_min_minutes,
         filters.time_max_minutes, 1),
        ("length_min_m", "length_max_m", filters.length_min_km, filters.length_max_km, 1000),
    ]  # fmt: skip
    for min_column, max_column, low, high, scale in ranges:
        if high is not None:
            track.append(f"t.{min_column} < :{max_column}")
            params[max_column] = high * scale
        if low is not None:
            track.append(f"t.{max_column} >= :{min_column}")
            params[min_column] = low * scale

    sql = ""
    if track:
        sql += f"AND (s.type <> 'track' OR ({' AND '.join(track)}))\n"
    if filters.hut_bookable:
        sql += "AND (s.type <> 'hut' OR h.bookable = 'Yes')\n"
    if filters.campsite_categories:
        sql += "AND (s.type <> 'campsite' OR c.campsite_category = ANY(:categories))\n"
        params["categories"] = filters.campsite_categories
    return sql, params


def items_in_area(
    db: Session, area_sql: str, params: dict, limit: int, offset: int
) -> list[RowMapping]:
    """One page of tracks, huts and campsites in the area. Items with a card photo
    come first, items without one last (2026-12-29). Inside each group: nearest
    first when the request has a point, otherwise by name."""
    # The inner query works out each item's card photo and distance, so the outer
    # one can sort by them (ORDER BY cannot use a column alias inside an expression).
    sql = f"""
        SELECT type, id, key, name, region, lat, lng, difficulty, completion_time,
               thumbnail_url
        FROM (
            SELECT s.type, s.ref_id AS id, {ITEM_KEY}, s.name, s.context AS region,
                   ST_Y(s.point) AS lat, ST_X(s.point) AS lng,
                   t.difficulty, t.completion_time,
                   {THUMBNAIL},
                   -- for a track: its nearest point. Only sorts: the distance is
                   -- not sent (it was from the map's middle, not from the user,
                   -- so "km away" misled)
                   ST_Distance(COALESCE(t.geom, s.point)::geography,
                               p.here::geography) AS distance_m
            {ITEMS_FROM} {area_sql}
        ) i
        -- No photo = NULL, or DOC's grey "no photo" picture (migration 023)
        ORDER BY (thumbnail_url IS NULL OR thumbnail_url LIKE '%/no-photo/%'),
                 distance_m NULLS LAST,  -- no point = by name
                 name, type, id
        LIMIT :limit OFFSET :offset
    """
    rows = db.execute(text(sql), {**params, "limit": limit, "offset": offset})
    return list(rows.mappings())


def markers_in_area(db: Session, area_sql: str, params: dict, limit: int) -> list[RowMapping]:
    """Every track, hut and campsite in the area, for the map. The same FROM and
    WHERE as items_in_area, so the map shows exactly the list's items (the list
    shows them a page at a time). A fixed order, so the same area gives the same
    answer."""
    sql = f"""
        SELECT s.type, s.ref_id AS id, {ITEM_KEY}, s.name, s.context AS region,
               ST_Y(s.point) AS lat, ST_X(s.point) AS lng, t.difficulty,
               {THUMBNAIL}
        {ITEMS_FROM} {area_sql}
        ORDER BY s.type, s.ref_id
        LIMIT :limit
    """
    return list(db.execute(text(sql), {**params, "limit": limit}).mappings())


def count_items_in_area(db: Session, area_sql: str, params: dict) -> int:
    sql = f"SELECT count(*) {ITEMS_FROM} {area_sql}"
    return db.execute(text(sql), params).scalar_one()


# ---------- The detail page: an item + its DOC page ----------

ITEM_TABLES = {"track": "trail_tracks", "hut": "trail_huts", "campsite": "trail_campsites"}
# trail_tracks has no asset_id column (a track's key is its DOC link id)
ASSET_ID = {"track": "NULL", "hut": "x.asset_id", "campsite": "x.asset_id"}


def item_with_doc_page(
    db: Session, item_type: str, item_id: int, non_commercial: bool
) -> RowMapping | None:
    """One item and (LEFT JOIN) its DOC page, found by the link id in source_page_url.
    Region and point come from the search index, as in the result list (so the detail
    page and the list card agree). item_type comes from the path's Literal, never
    free text."""
    table = ITEM_TABLES[item_type]
    sql = f"""
        SELECT x.id, trail_item_key(:type, x.source_page_url, {ASSET_ID[item_type]}) AS key,
               x.name, s.context AS region,
               ST_Y(s.point) AS lat, ST_X(s.point) AS lng,
               trail_card_thumbnail(:type,
                   trail_item_key(:type, x.source_page_url, {ASSET_ID[item_type]}),
                   x.thumbnail_url, trail_doc_link_id(x.source_page_url),
                   :non_commercial) AS thumbnail_url,
               x.source_page_url,
               p.link_id, p.page_type, p.url AS doc_url, p.place, p.region AS doc_region,
               p.intro, p.booking_url, p.key_facts, p.highlights, p.notices, p.sections,
               p.related, p.contact, p.fetched_at
        FROM {table} x
        JOIN trail_search_index s ON s.kind = 'item' AND s.type = :type AND s.ref_id = x.id
        LEFT JOIN trail_doc_pages p ON p.link_id = trail_doc_link_id(x.source_page_url)
        WHERE x.id = :id
    """
    params = {"id": item_id, "type": item_type, "non_commercial": non_commercial}
    return db.execute(text(sql), params).mappings().first()


def photos_we_may_show(db: Session, link_id: str, non_commercial: bool) -> list[RowMapping]:
    """A page's photos, hero first, WITHOUT © and unknown-licence ones (DOC's rules:
    © needs the owner's permission; unknown: we can't tell, so we don't show it).
    non_commercial=False also leaves out CC ...-NC photos."""
    sql = """
        SELECT url, alt, caption, credit, licence, licence_url
        FROM trail_doc_photos
        WHERE link_id = :link_id
          AND trail_photo_may_show(licence, :nc)  -- migration 022, as on the cards
        ORDER BY position
    """
    return list(db.execute(text(sql), {"link_id": link_id, "nc": non_commercial}).mappings())


def external_photos(db: Session, item_type: str, item_key: str) -> list[RowMapping]:
    """Photos from outside DOC (migration 019) for one item, the best first."""
    sql = """
        SELECT source, title, image_url, page_url, author, licence
        FROM trail_external_photos
        WHERE item_type = :type AND item_key = :key
        ORDER BY position
    """
    return list(db.execute(text(sql), {"type": item_type, "key": item_key}).mappings())


def items_for_doc_urls(db: Session, urls: list[str]) -> dict[str, tuple[str, int]]:
    """DOC page URL -> (item type, id) of the item in our data with that page, so a
    related item ("Tracks to this hut") can open in the app. URLs are compared
    without a trailing slash."""
    if not urls:
        return {}
    sql = """
        SELECT rtrim(p.url, '/') AS url, x.item_type, x.id
        FROM trail_doc_pages p
        CROSS JOIN LATERAL (
            SELECT 'track' AS item_type, id FROM trail_tracks
                WHERE trail_doc_link_id(source_page_url) = p.link_id
            UNION ALL
            SELECT 'hut', id FROM trail_huts
                WHERE trail_doc_link_id(source_page_url) = p.link_id
            UNION ALL
            SELECT 'campsite', id FROM trail_campsites
                WHERE trail_doc_link_id(source_page_url) = p.link_id
            ORDER BY 2
            LIMIT 1
        ) x
        WHERE rtrim(p.url, '/') = ANY(:urls)
    """
    clean = [u.rstrip("/") for u in urls]
    rows = db.execute(text(sql), {"urls": clean}).mappings()
    return {r["url"]: (r["item_type"], r["id"]) for r in rows}


# ---------- Facilities and places (OpenStreetMap points) ----------


def facilities_in_bbox(db: Session, params: dict, types: list[str], limit: int) -> list[RowMapping]:
    """OSM facilities and peaks in the bbox (the table is in WGS84, so the envelope
    needs no transform and && uses the GIST index). Named ones first, so a limit
    cuts the unnamed ones. types comes from the query's Literal, never free text."""
    sql = """
        SELECT id, facility_type AS type, name, elevation,
               ST_Y(geom) AS lat, ST_X(geom) AS lng
        FROM trail_osm_facilities
        WHERE geom && ST_MakeEnvelope(:min_lng, :min_lat, :max_lng, :max_lat, 4326)
          AND facility_type = ANY(:types)
        ORDER BY name IS NULL, id
        LIMIT :limit
    """
    return list(db.execute(text(sql), {**params, "types": types, "limit": limit}).mappings())
