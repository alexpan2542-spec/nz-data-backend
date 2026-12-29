"""Dry run: could Wikimedia Commons give a photo to the items that have none we may show?

Usage:
    .venv/bin/python -m etl.trails.commons_dry_run              # all target items (~1 h)
    .venv/bin/python -m etl.trails.commons_dry_run --limit 30   # a small test
    .venv/bin/python -m etl.trails.commons_dry_run --save       # + save to the database
    .venv/bin/python -m etl.trails.commons_dry_run --save --include-nearby

Without --save it is a DRY RUN: nothing is written to the database. The output is a
report, to decide what to import:
    data/reports/commons_dry_run.md     counts, and the reasons photos were left out
    data/reports/commons_dry_run.html   the chosen photos as thumbnails, to look at
    data/reports/commons_dry_run.json   everything, for a later import step

Target items: tracks, huts and campsites whose DOC page has no photo we may show (only
"©" or unknown-licence photos, or none at all): the cards show DOC's thumbnail, but the
detail page has no photo.

How a photo is found (Commons API, no key needed):
1. Geosearch for files near the item: a hut or campsite's point; a track's line, at a
   point every SEARCH_STEP_M along it (at most MAX_SEARCH_POINTS). One point at a time:
   the search stops at the first point that gives a photo we can use (one photo per
   item is enough, and it saves many requests on long tracks).
2. imageinfo for the new files: licence, author, size, type, a 640 px thumbnail.
3. Keep a file only if:
   - its licence lets us show it with a credit (CC BY, CC BY-SA, CC0, public domain);
   - it is a photo (JPEG/PNG), at least MIN_WIDTH px wide;
   - its title isn't obvious noise (space station photos, maps, logos...);
   - it is within MAX_DIST_M of the track's line (or the hut/campsite).
4. Score: words shared with the item's name count most, then nearness. Keep the best
   MAX_PER_ITEM. A photo with no shared word is "nearby" only (often a flower or a road):
   the report counts both kinds, so the decision can be made on real numbers.

--save (in one transaction) replaces every Commons row of trail_external_photos
(migration 019) with the photos found: by default only those whose title shares a word
with the item's name; --include-nearby saves the "nearby only" ones too. Links and
credits only: no photo files are downloaded. Answers come from the cache, so a --save
right after a dry run asks Wikimedia (almost) nothing.

Being polite to Wikimedia: a plain User-Agent, one request every 2 seconds, `maxlag`. On
"429 Too Many Requests" it waits as long as Retry-After says, and stops after
MAX_RETRIES in a row (the report covers what was checked). Answers are cached in
data/raw/commons/, so a re-run (or a stopped run, started again) asks nothing twice.
"""

import argparse
import hashlib
import html
import json
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field

from etl.common import DATA_DIR, connect

API = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = "KiwiTrail-dev/0.1 (learning project)"
DELAY = 2.0  # seconds between live requests (0.3 and 1.0 got many "429 Too Many Requests")
MAX_RETRIES = 3  # 429s in a row before the run stops
CACHE = DATA_DIR / "raw" / "commons"
REPORTS = DATA_DIR / "reports"

SEARCH_RADIUS_M = 1500  # each geosearch; the distance check below is stricter
SEARCH_STEP_M = 2500  # along a track
MAX_SEARCH_POINTS = 4  # 8 took too long (Wikimedia allows ~10 requests a minute)
MAX_DIST_M = {"track": 300, "hut": 500, "campsite": 500}
MIN_WIDTH = 800
MAX_PER_ITEM = 1  # "at least one photo" is enough

# Licences we may show with a credit. Commons doesn't allow NC or ND files at all.
FREE_LICENCE = re.compile(r"^(cc[ -]by(-sa)?[ -]\d\.\d.*|cc0.*|public domain.*|pd.*)$", re.I)
# Titles that are never a photo of the place
NOISE = re.compile(
    r"\b(iss\d{3}|view of earth|map|locator|logo|diagram|coat of arms|flag|svg|chart|plan)\b",
    re.I,
)
# Words that say what an item is, not which one: not counted as "shared"
GENERIC = {
    "track", "tracks", "walk", "walks", "walkway", "hut", "huts", "campsite", "campground",
    "route", "loop", "circuit", "trail", "the", "and", "to", "of", "a", "via", "at", "in",
    "nz", "new", "zealand", "jpg", "jpeg", "png", "dsc", "img",
}  # fmt: skip

# Items whose DOC page has no photo we may show (the same rule as the detail API,
# with NC photos allowed: settings.show_non_commercial_photos is on)
TARGETS_SQL = """
WITH items AS (
    SELECT 'track' AS type, id, name, trail_doc_link_id(source_page_url) AS lid,
           trail_item_key('track', source_page_url, NULL) AS key
    FROM trail_tracks
    UNION ALL
    SELECT 'hut', id, name, trail_doc_link_id(source_page_url),
           trail_item_key('hut', source_page_url, asset_id)
    FROM trail_huts
    UNION ALL
    SELECT 'campsite', id, name, trail_doc_link_id(source_page_url),
           trail_item_key('campsite', source_page_url, asset_id)
    FROM trail_campsites
)
SELECT i.type, i.id, i.key, i.name,
       EXISTS (SELECT 1 FROM trail_doc_photos f WHERE f.link_id = i.lid) AS has_doc_photos
FROM items i
WHERE NOT EXISTS (
    SELECT 1 FROM trail_doc_photos f
    WHERE f.link_id = i.lid AND f.licence NOT IN ('copyright', 'unknown'))
ORDER BY i.type, i.id
"""

TABLES = {"track": "trail_tracks", "hut": "trail_huts", "campsite": "trail_campsites"}

# Where to search: a point, or points every SEARCH_STEP_M along each part of a line
SEARCH_POINTS_SQL = """
WITH parts AS (SELECT (ST_Dump(geom)).geom AS part FROM {table} WHERE id = %(id)s)
SELECT ST_Y(d.geom), ST_X(d.geom)
FROM parts,
LATERAL ST_Dump(CASE
    WHEN ST_GeometryType(part) = 'ST_Point' THEN part
    ELSE ST_LineInterpolatePoints(
        part, LEAST(1.0, %(step)s / GREATEST(ST_Length(part::geography), 1)), true)
END) AS d
LIMIT %(max)s
"""

DISTANCES_SQL = """
SELECT c.n, ST_Distance(t.geom::geography,
                        ST_SetSRID(ST_MakePoint(c.lng, c.lat), 4326)::geography)
FROM {table} t, unnest(%(ns)s::int[], %(lngs)s::float8[], %(lats)s::float8[]) AS c(n, lng, lat)
WHERE t.id = %(id)s
"""

_last_request = 0.0


class Stopped(Exception):
    """Wikimedia keeps saying "too many requests": stop the run."""


@dataclass
class Candidate:
    title: str
    page_url: str
    thumb_url: str
    licence: str
    author: str
    width: int
    lat: float
    lng: float
    distance_m: float = 0.0
    shared_words: list[str] = field(default_factory=list)
    score: float = 0.0


def words(text: str) -> set[str]:
    """'Kawatiri Historic Railway Walk' -> {'kawatiri', 'historic', 'railway'}:
    lower case, no macrons, no generic words or numbers."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return {w for w in re.findall(r"[a-z]+", plain) if w not in GENERIC and len(w) > 2}


def get(params: dict) -> dict:
    """One Commons API call, cached on disk by its query."""
    params = {"format": "json", "formatversion": "2", "maxlag": "5", **params}
    query = urllib.parse.urlencode(sorted(params.items()))
    path = CACHE / f"{hashlib.sha1(query.encode()).hexdigest()}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))

    global _last_request
    request = urllib.request.Request(f"{API}?{query}", headers={"User-Agent": USER_AGENT})
    for attempt in range(MAX_RETRIES + 1):
        wait = DELAY - (time.monotonic() - _last_request)
        if wait > 0:
            time.sleep(wait)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                body = response.read().decode("utf-8")
            break
        except urllib.error.HTTPError as error:
            if error.code != 429:
                raise
            if attempt == MAX_RETRIES:
                raise Stopped("Wikimedia keeps answering 429: stopped") from None
            pause = int(error.headers.get("Retry-After") or 30)
            print(f"  429: waiting {pause} s", file=sys.stderr)
            time.sleep(min(pause, 300))
        finally:
            _last_request = time.monotonic()
    data = json.loads(body)
    if "error" in data:  # e.g. maxlag: don't cache, so a re-run asks again
        raise RuntimeError(f"Commons API error: {data['error'].get('code')}")
    path.write_text(body, encoding="utf-8")
    return data


def geosearch(lat: float, lng: float) -> dict[str, tuple[float, float]]:
    """Files (namespace 6) within SEARCH_RADIUS_M: title -> (lat, lng)."""
    data = get(
        {
            "action": "query",
            "list": "geosearch",
            "gscoord": f"{lat:.5f}|{lng:.5f}",
            "gsradius": str(SEARCH_RADIUS_M),
            "gsnamespace": "6",
            "gslimit": "50",
        }
    )
    # float(): Commons sends a whole number as an int (-41 not -41.0), and psycopg
    # won't send a list that mixes ints and floats
    return {
        g["title"]: (float(g["lat"]), float(g["lon"]))
        for g in data.get("query", {}).get("geosearch", [])
    }


def strip_tags(text: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", text)).strip()


def file_info(titles: list[str]) -> dict[str, dict]:
    """imageinfo for up to 50 files a call: title -> its info."""
    infos: dict[str, dict] = {}
    for start in range(0, len(titles), 50):
        data = get(
            {
                "action": "query",
                "titles": "|".join(sorted(titles[start : start + 50])),
                "prop": "imageinfo",
                "iiprop": "url|size|mime|extmetadata",
                "iiurlwidth": "640",
                "iiextmetadatafilter": "LicenseShortName|Artist",
            }
        )
        for page in data.get("query", {}).get("pages", []):
            if page.get("imageinfo"):
                infos[page["title"]] = page["imageinfo"][0]
    return infos


def candidates_for(conn, item: dict, reasons: dict[str, int]) -> list[Candidate]:
    table = TABLES[item["type"]]
    points = conn.execute(
        SEARCH_POINTS_SQL.format(table=table),
        {"id": item["id"], "step": SEARCH_STEP_M, "max": MAX_SEARCH_POINTS},
    ).fetchall()
    seen: set[str] = set()
    best: list[Candidate] = []
    for lat, lng in points:
        new = {t: p for t, p in geosearch(lat, lng).items() if t not in seen}
        seen |= set(new)
        if new:
            best += usable(conn, item, new, reasons)
        if best:  # a usable photo: no need to search further along the track
            break
    best.sort(key=lambda c: c.score, reverse=True)
    return best[:MAX_PER_ITEM]


def usable(
    conn, item: dict, found: dict[str, tuple[float, float]], reasons: dict[str, int]
) -> list[Candidate]:
    """The files we may show, near enough to the item, scored."""
    table = TABLES[item["type"]]
    infos = file_info(list(found))
    kept: list[Candidate] = []
    for title, (lat, lng) in found.items():
        info = infos.get(title)
        if not info:
            reasons["no info"] += 1
            continue
        meta = info.get("extmetadata", {})
        licence = strip_tags(meta.get("LicenseShortName", {}).get("value", ""))
        if not FREE_LICENCE.match(licence):
            reasons["licence"] += 1
            continue
        if info.get("mime") not in ("image/jpeg", "image/png"):
            reasons["not a photo"] += 1
            continue
        if info.get("width", 0) < MIN_WIDTH:
            reasons["too small"] += 1
            continue
        if NOISE.search(title):
            reasons["noise title"] += 1
            continue
        kept.append(
            Candidate(
                title=title.removeprefix("File:"),
                page_url=info.get("descriptionurl", ""),
                thumb_url=info.get("thumburl", ""),
                licence=licence,
                author=strip_tags(meta.get("Artist", {}).get("value", ""))[:120],
                width=info.get("width", 0),
                lat=lat,
                lng=lng,
            )
        )
    if not kept:
        return []

    # How far each is from the real track line / hut / campsite
    rows = conn.execute(
        DISTANCES_SQL.format(table=table),
        {
            "id": item["id"],
            "ns": list(range(len(kept))),
            "lngs": [c.lng for c in kept],
            "lats": [c.lat for c in kept],
        },
    ).fetchall()
    name_words = words(item["name"])
    near: list[Candidate] = []
    for n, distance in rows:
        c = kept[n]
        c.distance_m = round(distance)
        if c.distance_m > MAX_DIST_M[item["type"]]:
            reasons["too far"] += 1
            continue
        c.shared_words = sorted(name_words & words(c.title))
        # Each shared name word is worth more than being right on the line
        c.score = round(len(c.shared_words) * 2 + (1 - c.distance_m / MAX_DIST_M[item["type"]]), 2)
        near.append(c)
    return near


def write_reports(
    results: list[dict], reasons: dict[str, int], total: int, saved: int | None
) -> None:
    """saved: photos written to the database (--save), or None for a dry run."""
    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / "commons_dry_run.json").write_text(
        json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8"
    )

    def count(type_: str | None, kind: str) -> int:
        rows = [r for r in results if type_ is None or r["type"] == type_]
        if kind == "any":
            return sum(1 for r in rows if r["photos"])
        return sum(1 for r in rows if any(p["shared_words"] for p in r["photos"]))

    lines = [
        "# Wikimedia Commons dry run",
        "",
        f"Target items (no DOC photo we may show): **{total}**. "
        + (
            "Nothing was written to the database (dry run)."
            if saved is None
            else f"Saved **{saved}** photos to trail_external_photos."
        ),
        "",
        "| Type | Items | With a nearby free photo | With a photo that names it |",
        "|---|---|---|---|",
    ]
    for type_ in ("track", "hut", "campsite", None):
        rows = [r for r in results if type_ is None or r["type"] == type_]
        label = type_ or "**All**"
        lines.append(f"| {label} | {len(rows)} | {count(type_, 'any')} | {count(type_, 'named')} |")
    lines += [
        "",
        "\"Names it\": the photo's title shares a word with the item's name (e.g. both say",
        '"Kawatiri"). "Nearby" only: free and close, but it may be a flower or a road.',
        "",
        "## Files left out, and why",
        "",
    ]
    lines += [f"- {reason}: {n}" for reason, n in sorted(reasons.items(), key=lambda x: -x[1])]
    lines += ["", "The photos themselves: commons_dry_run.html (open it in a browser)."]
    (REPORTS / "commons_dry_run.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # A page to look at the chosen photos: names first, then nearby-only
    def shared(p: dict) -> str:
        return f" · <b>{html.escape(', '.join(p['shared_words']))}</b>" if p["shared_words"] else ""

    def card(r: dict) -> str:
        photos = "".join(
            f'<figure><a href="{html.escape(p["page_url"])}"><img loading="lazy" '
            f'src="{html.escape(p["thumb_url"])}" alt=""></a><figcaption>'
            f"{html.escape(p['title'][:60])}<br>{html.escape(p['licence'])} · "
            f"{html.escape(p['author'][:40])} · {p['distance_m']} m"
            f"{shared(p)}"
            f"</figcaption></figure>"
            for p in r["photos"]
        )
        title = f"{html.escape(r['name'])} <small>{r['type']}</small>"
        return f"<section><h2>{title}</h2>{photos}</section>"

    with_photos = [r for r in results if r["photos"]]
    with_photos.sort(key=lambda r: -max(p["score"] for p in r["photos"]))
    page = (
        "<!doctype html><meta charset=utf-8><title>Commons dry run</title><style>"
        "body{font:14px system-ui;margin:24px;color:#202124}section{margin:0 0 20px}"
        "h2{font-size:15px;margin:0 0 6px}small{color:#5f6368;font-weight:400}"
        "figure{display:inline-block;width:220px;margin:0 10px 0 0;vertical-align:top}"
        "img{width:220px;height:150px;object-fit:cover;border-radius:6px;background:#eee}"
        "figcaption{font-size:11px;color:#5f6368}</style>"
        f"<h1>Commons dry run: {len(with_photos)} of {total} items have a candidate</h1>"
        "<p>Photos from Wikimedia Commons (free licences). Bold words are shared with the "
        "item's name. Click a photo for its Commons page.</p>"
        + "".join(card(r) for r in with_photos)
    )
    (REPORTS / "commons_dry_run.html").write_text(page, encoding="utf-8")


SAVE_SQL = """
INSERT INTO trail_external_photos
    (item_type, item_key, position, source, title, image_url, page_url, author, licence,
     distance_m, shared_words)
VALUES (%s, %s, %s, 'commons', %s, %s, %s, %s, %s, %s, %s)
"""


def save(conn, results: list[dict], include_nearby: bool) -> int:
    """Replace all Commons photos with these (one transaction: the caller's `with`).
    Only photos that name the item, unless include_nearby."""
    conn.execute("DELETE FROM trail_external_photos WHERE source = 'commons'")
    saved = 0
    for r in results:
        photos = [p for p in r["photos"] if include_nearby or p["shared_words"]]
        for position, p in enumerate(photos):
            if not (p["thumb_url"].startswith("https://") and p["page_url"].startswith("https://")):
                continue
            conn.execute(
                SAVE_SQL,
                (
                    r["type"], r["key"], position, p["title"], p["thumb_url"], p["page_url"],
                    p["author"] or None, p["licence"], p["distance_m"], p["shared_words"],
                ),
            )  # fmt: skip
            saved += 1
    return saved


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--limit", type=int, help="only the first N target items")
    parser.add_argument("--save", action="store_true", help="save the photos found")
    parser.add_argument(
        "--include-nearby", action="store_true", help="with --save: also nearby-only photos"
    )
    args = parser.parse_args()
    if args.save and args.limit:
        # --save replaces ALL Commons rows: with --limit, the other items would lose theirs
        parser.error("--save can't be used with --limit")
    CACHE.mkdir(parents=True, exist_ok=True)

    reasons: dict[str, int] = {
        k: 0 for k in ("no info", "licence", "not a photo", "too small", "noise title", "too far")
    }
    results: list[dict] = []
    with connect() as conn:
        rows = conn.execute(TARGETS_SQL).fetchall()
        items = [
            {"type": t, "id": i, "key": k, "name": n, "has_doc_photos": h} for t, i, k, n, h in rows
        ][: args.limit]
        print(f"{len(rows)} target items; checking {len(items)}", flush=True)
        for n, item in enumerate(items, start=1):
            try:
                photos = candidates_for(conn, item, reasons)
            except Stopped as error:
                print(error, file=sys.stderr)
                break
            except (urllib.error.URLError, RuntimeError, TimeoutError) as error:
                print(f"  {item['type']} {item['id']}: {error}", file=sys.stderr)
                photos = []
            results.append({**item, "photos": [asdict(p) for p in photos]})
            if n % 25 == 0 or n == len(items):
                found = sum(1 for r in results if r["photos"])
                print(f"  {n}/{len(items)} checked, {found} with a candidate", flush=True)

        saved_count: int | None = None
        stopped_early = len(results) < len(items)
        if args.save and stopped_early:
            print("Not saved: the run stopped early (start it again to finish)", file=sys.stderr)
        elif args.save:
            saved_count = save(conn, results, args.include_nearby)
            print(f"Saved {saved_count} photos to trail_external_photos")

    write_reports(results, reasons, len(results), saved_count)
    print(f"Reports: {REPORTS / 'commons_dry_run.md'} and .html")


if __name__ == "__main__":
    main()
