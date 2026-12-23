"""Download ERO school pages and new-format school report PDFs into data/raw/ero/.

Usage:
    .venv/bin/python -m etl.schools.fetch_ero                 # every open school
    .venv/bin/python -m etl.schools.fetch_ero --limit 20      # a small test
    .venv/bin/python -m etl.schools.fetch_ero --ids 120 1940  # these MoE numbers only
    .venv/bin/python -m etl.schools.fetch_ero --max-age 90    # refetch pages older than 90 days

This script only DOWNLOADS. etl/import_ero.py reads the saved files into the database,
so the parser can be improved and re-run without visiting ERO again.

Being polite to ero.govt.nz (content is CC BY 4.0; robots.txt allows these pages):
- one request every DELAY seconds, our own User-Agent, no parallel requests;
- files already saved are skipped (so a stopped run can simply be started again);
- stops at once on 403 or 429 (the site asking us to slow down or stop).

ERO's institution id is the MoE school number, and the slug in the URL is not checked
(/institution/120/x works), so no search is needed.
"""

import argparse
import gzip
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from etl.common import DATA_DIR, connect

BASE = "https://www.ero.govt.nz"
USER_AGENT = "nz-school-map/0.1 (portfolio project; 1 request every 2 s)"
DELAY = 2.0
OUT = DATA_DIR / "raw" / "ero"
PAGES = OUT / "pages"  # {moe}.html.gz
PDFS = OUT / "pdf"  # {moe}-{file name from ERO}.pdf

# New-format school reports: "/media/4sef3jcn/school-report-ōtūmoetai-college-120.pdf"
PDF_LINK_RE = re.compile(r'href="(/media/[^"]+?\.pdf)"', re.I)

_last_request = 0.0


class Blocked(Exception):
    """The site answered 403 or 429: stop the whole run."""


def slug(name: str) -> str:
    """'Ōtūmoetai College' -> 'otumoetai-college' (for a readable URL only)."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-") or "school"


def get(url: str) -> bytes | None:
    """GET with the delay and User-Agent. None for 404; raises Blocked for 403/429."""
    global _last_request
    wait = _last_request + DELAY - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(3):
        _last_request = time.monotonic()
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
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


def page_url(moe: int, name: str) -> str:
    return f"{BASE}/institution/{moe}/{slug(name)}"


def pdf_links(html: str) -> list[str]:
    """New-format report PDFs linked from a school page (usually 0 or 1)."""
    links = []
    for href in PDF_LINK_RE.findall(html):
        file_name = urllib.parse.unquote(href.rsplit("/", 1)[-1]).lower()
        if file_name.startswith("school-report") and href not in links:
            links.append(href)
    return links


def fetch_school(moe: int, name: str, max_age_days: float | None) -> tuple[str, int]:
    """Save the page (and its report PDFs). Returns (page status, PDFs downloaded)."""
    page_file = PAGES / f"{moe}.html.gz"
    fresh = page_file.exists() and (
        max_age_days is None or time.time() - page_file.stat().st_mtime < max_age_days * 86400
    )
    if fresh:
        html = gzip.decompress(page_file.read_bytes()).decode("utf-8")
        status = "cached"
    else:
        body = get(page_url(moe, name))
        if body is None:
            return "not found", 0
        page_file.write_bytes(gzip.compress(body))
        html = body.decode("utf-8")
        status = "fetched"

    downloaded = 0
    for href in pdf_links(html):
        file_name = urllib.parse.unquote(href.rsplit("/", 1)[-1])
        pdf_file = PDFS / f"{moe}-{file_name}"
        if pdf_file.exists():
            continue
        body = get(BASE + urllib.parse.quote(href))
        if body and body.startswith(b"%PDF"):
            pdf_file.write_bytes(body)
            downloaded += 1
    return status, downloaded


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--limit", type=int, help="only the first N schools")
    parser.add_argument("--ids", type=int, nargs="+", help="only these MoE numbers")
    parser.add_argument("--max-age", type=float, help="refetch pages older than N days")
    args = parser.parse_args()

    PAGES.mkdir(parents=True, exist_ok=True)
    PDFS.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        schools = conn.execute(
            "SELECT moe_number, name FROM school_directory WHERE status <> 'closed' "
            "AND (%(ids)s::int[] IS NULL OR moe_number = ANY(%(ids)s)) ORDER BY moe_number",
            {"ids": args.ids},
        ).fetchall()
    if args.limit:
        schools = schools[: args.limit]

    counts = {"fetched": 0, "cached": 0, "not found": 0}
    pdfs = 0
    started = time.monotonic()
    try:
        for i, (moe, name) in enumerate(schools, 1):
            status, downloaded = fetch_school(moe, name, args.max_age)
            counts[status] += 1
            pdfs += downloaded
            if i % 50 == 0 or i == len(schools):
                minutes = (time.monotonic() - started) / 60
                print(
                    f"  {i}/{len(schools)} schools, {pdfs} new PDFs, {minutes:.0f} min", flush=True
                )
    except Blocked as e:
        sys.exit(f"STOP: ERO answered {e}. Wait before trying again (files so far are kept).")
    print(f"Done: {counts}, {pdfs} PDFs downloaded.")


if __name__ == "__main__":
    main()
