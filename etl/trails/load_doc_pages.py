"""Load the parsed DOC pages into trail_doc_pages and trail_doc_photos.

Usage (after fetch_doc_pages and parse_doc_pages):
    .venv/bin/python -m etl.trails.load_doc_pages
    .venv/bin/python -m etl.trails.load_doc_pages path/to/doc_pages.jsonl

Step 3 of the DOC pages import (PLAN.md). It reads data/processed/doc_pages.jsonl
(written by parse_doc_pages) and REPLACES all rows of both tables in one transaction:
if anything fails, the old rows stay. Every line is checked against the parser's
DocPage model first, so a wrong shape stops the load before the database changes.

The saved HTML pages in data/raw/doc_pages/ are NOT deleted: Alex decides when they
are no longer needed (they let the parser be fixed and re-run without fetching again).
"""

import json
import sys
from pathlib import Path

from pydantic import ValidationError

from etl.common import connect, update_data_source
from etl.trails.parse_doc_pages import OUT as JSONL
from etl.trails.parse_doc_pages import DocPage

PAGE_COLUMNS = [
    "link_id", "url", "doc_type", "page_type", "name", "place", "region", "intro",
    "booking_url", "alerts_guid", "key_facts", "highlights", "notices", "sections",
    "related", "contact", "fetched_at",
]  # fmt: skip
JSON_COLUMNS = {"key_facts", "highlights", "notices", "sections", "related", "contact"}
PHOTO_COLUMNS = ["link_id", "position", "url", "alt", "caption", "credit", "licence", "licence_url"]
ITEM_TABLES = {"track": "trail_tracks", "hut": "trail_huts", "campsite": "trail_campsites"}


def read_pages(path: Path) -> list[DocPage]:
    """Every line as a checked DocPage. Stops at the first bad line."""
    pages = []
    with path.open(encoding="utf-8") as f:
        for number, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                pages.append(DocPage.model_validate_json(line))
            except ValidationError as e:
                sys.exit(f"{path}:{number} is not a valid page:\n{e}")
    return pages


def page_row(page: DocPage) -> list:
    """One trail_doc_pages row. JSONB columns get JSON text; COPY turns it into jsonb."""
    data = page.model_dump(mode="json")
    return [
        json.dumps(data[c], ensure_ascii=False)
        if c in JSON_COLUMNS and data[c] is not None
        else data[c]
        for c in PAGE_COLUMNS
    ]


def main() -> None:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else JSONL
    if len(sys.argv) > 2 or not path.exists():
        sys.exit(f"{__doc__}\nNo file {path}: run etl.trails.parse_doc_pages first.")
    pages = read_pages(path)
    if not pages:
        sys.exit(f"{path} has no pages: nothing loaded (the tables are unchanged).")

    with connect() as conn:  # one transaction: all or nothing
        conn.execute("DELETE FROM trail_doc_photos")
        conn.execute("DELETE FROM trail_doc_pages")
        with conn.cursor().copy(
            f"COPY trail_doc_pages ({', '.join(PAGE_COLUMNS)}) FROM STDIN"
        ) as copy:
            for page in pages:
                copy.write_row(page_row(page))
        photos = 0
        with conn.cursor().copy(
            f"COPY trail_doc_photos ({', '.join(PHOTO_COLUMNS)}) FROM STDIN"
        ) as copy:
            for page in pages:
                for position, photo in enumerate(page.photos):
                    copy.write_row(
                        [page.link_id, position, photo.url, photo.alt, photo.caption,
                         photo.credit, photo.licence, photo.licence_url]
                    )  # fmt: skip
                    photos += 1
        update_data_source(conn, "doc_pages", f"{len(pages)} pages", len(pages))

        print(f"Loaded {len(pages)} pages and {photos} photos.")
        # How many items now have their page (the rest: not fetched yet, or DOC has none)
        for item_type, table in ITEM_TABLES.items():
            total, with_page = conn.execute(
                f"""
                SELECT count(*), count(p.link_id)
                FROM {table} x
                LEFT JOIN trail_doc_pages p ON p.link_id = trail_doc_link_id(x.source_page_url)
                """
            ).fetchone()
            print(f"  {item_type}s with a DOC page: {with_page} of {total}")


if __name__ == "__main__":
    main()
