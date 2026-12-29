"""Download the DOC web page of every track, hut and campsite into data/raw/doc_pages/.

Usage:
    .venv/bin/python -m etl.trails.fetch_doc_pages                # every page (~45 min)
    .venv/bin/python -m etl.trails.fetch_doc_pages --limit 20     # a small test
    .venv/bin/python -m etl.trails.fetch_doc_pages --types hut    # huts only
    .venv/bin/python -m etl.trails.fetch_doc_pages --max-age 14   # refetch pages older than 14 days

This script only DOWNLOADS (step 1 of the DOC pages import, PLAN.md). The next step,
parse_doc_pages, reads the saved files and never contacts DOC, so the parser can be
fixed and re-run as often as needed.

Which pages: the source_page_url of trail_tracks, trail_huts and trail_campsites. These
are DOC's short links (https://www.doc.govt.nz/link/<32 hex>.aspx) that redirect to the
real page. A file is named after that link id, not our item id, because a few items
share one page (10 huts have the same link): each page is downloaded once.

Saved files, in data/raw/doc_pages/:
    <link id>.html.gz   the page (gzip: ~5x smaller); the real URL is in its og:url tag
    <link id>.404       an empty marker: DOC has no page (so re-runs don't ask again)

Being polite to doc.govt.nz (site text is CC BY 4.0):
- robots.txt is read first, and every URL (the link and where it leads) is checked;
- one request every DELAY seconds, a plain User-Agent, no parallel requests;
- files already saved are skipped, so a stopped run can simply be started again;
- stops at once on 403 or 429 (the site asking us to slow down or stop).
"""

import argparse
import gzip
import re
import sys
import time
import urllib.error
import urllib.request
import urllib.robotparser

from etl.common import DATA_DIR, connect

BASE = "https://www.doc.govt.nz"
USER_AGENT = "KiwiTrail-dev/0.1 (learning project)"
DELAY = 1.0  # seconds between requests: 2,600 pages take about 45 minutes
OUT = DATA_DIR / "raw" / "doc_pages"

TABLES = {"track": "trail_tracks", "hut": "trail_huts", "campsite": "trail_campsites"}

# "https://www.doc.govt.nz/link/000a09c6dfde4dfeba62af4c7e6045ed.aspx" -> the 32 hex id
LINK_RE = re.compile(r"^https://www\.doc\.govt\.nz/link/([0-9a-f]{32})\.aspx$", re.I)

_last_request = 0.0


class Blocked(Exception):
    """DOC answered 403 or 429, or robots.txt says no: stop the whole run."""


def link_id(url: str) -> str | None:
    """The DOC link id of a source_page_url, or None if it isn't a DOC short link."""
    match = LINK_RE.match(url.strip())
    return match.group(1).lower() if match else None


def load_robots() -> urllib.robotparser.RobotFileParser:
    """DOC's robots.txt rules, read once at the start."""
    robots = urllib.robotparser.RobotFileParser(BASE + "/robots.txt")
    request = urllib.request.Request(BASE + "/robots.txt", headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        robots.parse(response.read().decode("utf-8", "replace").splitlines())
    return robots


def get(url: str, robots: urllib.robotparser.RobotFileParser) -> bytes | None:
    """GET with the delay and User-Agent, following DOC's redirect.

    None for 404. Raises Blocked for 403/429, or if robots.txt disallows the URL or
    the page it redirects to.
    """
    global _last_request
    if not robots.can_fetch(USER_AGENT, url):
        raise Blocked(f"robots.txt disallows {url}")
    wait = _last_request + DELAY - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(3):
        _last_request = time.monotonic()
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                final_url = response.geturl()  # where the short link led
                if not robots.can_fetch(USER_AGENT, final_url):
                    raise Blocked(f"robots.txt disallows {final_url} (from {url})")
                return response.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code in (403, 429):
                raise Blocked(f"{e.code} for {url}") from e
            if e.code >= 500 and attempt < 2:
                time.sleep(30 * (attempt + 1))  # server trouble: back off, then retry
                continue
            raise
        except urllib.error.URLError:
            if attempt < 2:
                time.sleep(30 * (attempt + 1))
                continue
            raise
    return None


def is_fresh(path, max_age_days: float | None) -> bool:
    """Saved already, and (with --max-age) not older than that."""
    if not path.exists():
        return False
    return max_age_days is None or time.time() - path.stat().st_mtime < max_age_days * 86400


def fetch_page(lid: str, url: str, robots, max_age_days: float | None) -> str:
    """Save one page. Returns 'fetched', 'cached' or 'not found'."""
    page_file = OUT / f"{lid}.html.gz"
    missing_file = OUT / f"{lid}.404"
    if is_fresh(page_file, max_age_days):
        return "cached"
    if is_fresh(missing_file, max_age_days):
        return "not found"

    body = get(url, robots)
    if body is None:
        missing_file.touch()
        page_file.unlink(missing_ok=True)  # DOC removed a page we had
        return "not found"
    page_file.write_bytes(gzip.compress(body))
    missing_file.unlink(missing_ok=True)
    return "fetched"


def pages_to_fetch(types: list[str]) -> tuple[dict[str, str], int]:
    """{link id: url} for the chosen item types, and the number of rows without a DOC link."""
    pages: dict[str, str] = {}
    bad = 0
    with connect() as conn:
        for item_type in types:
            rows = conn.execute(
                f"SELECT source_page_url FROM {TABLES[item_type]} "
                "WHERE source_page_url IS NOT NULL ORDER BY id"
            ).fetchall()
            for (url,) in rows:
                lid = link_id(url)
                if lid is None:
                    bad += 1
                else:
                    pages.setdefault(lid, url.strip())
    return pages, bad


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--limit", type=int, help="only the first N pages")
    parser.add_argument("--types", nargs="+", choices=list(TABLES), default=list(TABLES))
    parser.add_argument("--max-age", type=float, help="refetch pages older than N days")
    args = parser.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    pages, bad = pages_to_fetch(args.types)
    if bad:
        print(f"  {bad} rows have a source_page_url that is not a DOC link: skipped")
    todo = list(pages.items())[: args.limit] if args.limit else list(pages.items())
    print(f"{len(todo)} pages ({', '.join(args.types)})", flush=True)

    counts = {"fetched": 0, "cached": 0, "not found": 0}
    started = time.monotonic()
    try:
        robots = load_robots()
        for i, (lid, url) in enumerate(todo, 1):
            counts[fetch_page(lid, url, robots, args.max_age)] += 1
            if i % 100 == 0 or i == len(todo):
                minutes = (time.monotonic() - started) / 60
                print(f"  {i}/{len(todo)} pages, {counts}, {minutes:.0f} min", flush=True)
    except Blocked as e:
        sys.exit(f"STOP: {e}. Wait before trying again (pages so far are kept).")
    print(f"Done: {counts}.")


if __name__ == "__main__":
    main()
