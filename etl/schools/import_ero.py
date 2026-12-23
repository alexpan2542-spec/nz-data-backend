"""Import the ERO files saved by fetch_ero.py into school_ero_reviews / ero_judgements.

Usage:
    .venv/bin/python -m etl.schools.import_ero             # all saved pages
    .venv/bin/python -m etl.schools.import_ero --check 120 # print what one school parses to

Reads only local files (data/raw/ero/): never contacts ERO. Rebuilds both tables in
one transaction. Needs `pdftotext` (poppler) for the new-format PDFs.

From each school page: every report link (title + month). From each new-format PDF:
the Overview table: each area, ERO's judgement and one-line reason, plus the report
date and the student health and safety check.

The areas are NOT always the same 14: area schools add Reading, Writing and
Mathematics, and schools with a Māori-medium unit have extra areas. So every area is
kept with its label as printed, and the result is checked against the number the
report states ("for each of the 16 areas", or "more than 16 areas" when a Māori-medium
unit is reported separately). A PDF that doesn't match is kept as a
review with parse_status 'failed' and no judgements: never half-imported.
"""

import argparse
import gzip
import html as html_lib
import re
import subprocess
import sys
import unicodedata
import urllib.parse
from datetime import date, datetime
from pathlib import Path

from etl.common import DATA_DIR, connect, update_data_source

BASE = "https://www.ero.govt.nz"
OUT = DATA_DIR / "raw" / "ero"

JUDGEMENTS = {
    "excelling": "excelling",
    "doing well": "doing_well",
    "working towards": "working_towards",
    "improvement required": "improvement_required",
}
JUDGEMENT_WORDS = {"excelling", "doing", "well", "working", "towards", "improvement", "required"}
# Some Overviews print no section headings (e.g. Dargaville Intermediate 2026): then
# each area's group comes from these lists (as in the reports that do print them).
# An area in neither list -> the report is 'failed'.
CONDITION_AREAS = {
    "leadership",
    "teaching",
    "curriculum",
    "assessment",
    "school_improvement",
    "governance_and_the_school_board",
    "provision_for_students_with_additional_needs",
    "provision_for_learners_with_additional_needs",
}
OUTCOME_AREAS = {
    "student_achievement",
    "learner_achievement",
    "student_progress",
    "learner_progress",
    "attendance",
    "engagement_and_belonging",
    "equity",
}
# Literacy and numeracy areas vary a lot ("Reading and writing", "Pānui and Tuhituhi me
# te Pāngarau"): an area made only of these words is an outcome.
SUBJECT_WORDS = {
    "reading",
    "writing",
    "mathematics",
    "foundational",
    "literacy",
    "numeracy",
    "and",
    "me",
    "te",
    "panui",
    "tuhituhi",
    "pangarau",
}
SECTIONS = {  # Overview section heading -> area group
    "School conditions for success": "conditions",
    "Outcomes for students": "outcomes",
}

REPORT_LINK_RE = re.compile(r'<a[^>]+href="([^"]*reportId=[^"]*)"[^>]*>(.*?)</a>', re.DOTALL)
PDF_LINK_RE = re.compile(r'href="(/media/[^"]+?\.pdf)"', re.IGNORECASE)
H2_SCHOOL_REPORT_RE = re.compile(r"<h2[^>]*>\s*(School Report[^<]*?)\s*</h2>")
MONTH_RE = re.compile(
    r"(January|February|March|April|May|June|July|August|September|October|November|December)"
    r"\s+(\d{4})"
)
FOOTER_DATE_RE = re.compile(r"School Report\s+(\d{1,2} [A-Z][a-z]+ \d{4})")
# "for each of the 14 areas"; Belmont Intermediate 2026: "ERO makes judgements on 14 areas"
# (the first wording wins: it is the Overview's own sentence)
AREA_COUNT_RES = [
    re.compile(r"for each of the (\d+) areas"),
    re.compile(r"judgements on (\d+) areas"),
]
# No count at all (Centennial Park 2026): accept only this many areas or more, all of
# them known areas (see default_group)
MIN_AREAS_WITHOUT_COUNT = 13
# "ERO have reported on more than 16 areas because outcomes in the Māori medium unit
# are reported separately": then the count is a minimum
MORE_AREAS_RE = re.compile(r"more than (\d+) areas")
HEALTH_RE = re.compile(r"(Does not meet expectations?|Meets expectations?)", re.IGNORECASE)
OG_REPORT_RE = re.compile(
    r'og:url" content="https://www\.ero\.govt\.nz(/institution/[^"?]+?)/?\?+reportId=([0-9a-f-]+)'
)
HEADING_RE = re.compile(r"<h[1-3][^>]*>(.*?)</h[1-3]>", re.S)
NOT_A_REPORT_TYPE = {"Introduction", "Past Reports", "Context", ""}
CHUNK_RE = re.compile(r"\S+(?: \S+)*")  # runs of text separated by 2+ spaces
FOOTER_LINE_RE = re.compile(r"^\s*(Education Review Office|School Report\b)")


# --------------------------------------------------------------------------- school pages
def text_of(fragment: str) -> str:
    return " ".join(html_lib.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def month_of(title: str) -> date | None:
    m = MONTH_RE.search(title)
    return datetime.strptime(f"1 {m.group(1)} {m.group(2)}", "%d %B %Y").date() if m else None


def parse_page(html: str) -> tuple[list[dict], list[str]]:
    """(older reports, new-format PDF hrefs) linked from a school page."""
    older, seen = [], set()
    for href, inner in REPORT_LINK_RE.findall(html):
        title = text_of(inner).removeprefix("View this report :").strip()
        url = BASE + html_lib.unescape(href).split("&versionId=")[0]
        if url in seen or not title:
            continue
        seen.add(url)
        older.append({"title": title, "month": month_of(title), "url": url})
    pdfs = []
    for href in PDF_LINK_RE.findall(html):
        name = urllib.parse.unquote(href.rsplit("/", 1)[-1]).lower()
        if name.startswith("school-report") and href not in pdfs:
            pdfs.append(href)
    if not pdfs and (current := current_report(html)) and current["url"] not in seen:
        older.insert(0, current)
    return older, pdfs


def current_report(html: str) -> dict | None:
    """The report shown ON the page (not in "Past Reports"), for pages without a
    new-format PDF: e.g. Hillcrest Normal's "School Evaluation Report" April 2024, or
    the 2025 "School Report" in HTML (text sections, no area judgements).

    Its id is in the og:url meta tag; the headings are "<school> - April 2024" and
    then the report type."""
    og = OG_REPORT_RE.search(html)
    if not og:
        return None
    headings = [clean_heading(h) for h in HEADING_RE.findall(html)]
    for i, heading in enumerate(headings[:-1]):
        month = re.search(r" - " + MONTH_RE.pattern + r"$", heading)
        if not month:
            continue
        kind = headings[i + 1].removeprefix("Te Ara Huarau |").strip()
        if kind in NOT_A_REPORT_TYPE:
            kind = "ERO report"
        when = f"{month.group(1)} {month.group(2)}"
        # "Board Assurance ... Report 2024 to 2027" already has years: put the month in brackets
        title = f"{kind} ({when})" if re.search(r"\d", kind) else f"{kind} {when}"
        url = f"{BASE}{og.group(1)}?reportId={og.group(2)}"
        return {"title": title, "month": month_of(when), "url": url}
    return None


def clean_heading(fragment: str) -> str:
    text = text_of(fragment).replace("\u200b", "").replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


# --------------------------------------------------------------------------- new-format PDF
def pdf_text(path: Path) -> str:
    return subprocess.run(
        ["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True, check=True
    ).stdout


def area_key(label: str) -> str:
    """'Provision for students with additional needs' -> 'provision_for_students_with_...';
    macrons are dropped: 'Pānui' -> 'panui'."""
    plain = unicodedata.normalize("NFKD", label).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", plain.lower()).strip("_")


def default_group(area: str) -> str | None:
    """The group of an area when the Overview prints no section headings."""
    if area in CONDITION_AREAS:
        return "conditions"
    if area in OUTCOME_AREAS or set(area.split("_")) <= SUBJECT_WORDS:
        return "outcomes"
    return None


def overview_lines(text: str) -> list[str]:
    """The lines of the Overview table: after the 'Overview' heading, before 'Full Report'."""
    start = re.search(r":\s*Overview\s*\n", text)
    end = re.search(r":\s*Full Report\s*\n", text)
    if not start:
        return []
    return text[start.end() : end.start() if end else None].splitlines()


TRAILING_JUDGEMENT_RE = re.compile(
    r"^(.*?\S) (Excelling|Doing well|Working towards|Improvement required)$", re.IGNORECASE
)


def classify_line(raw: str) -> list[tuple[str, str]]:
    """One Overview line -> [(kind, text)], kind = label / judgement / reason.

    Chunks are separated by 2+ spaces. Text at the left edge is the label (a wrapped
    "School / improvement" is still label); a chunk of judgement words is the
    judgement; the rest is the reason. A label with its judgement after ONE space
    ("School improvement Working towards", National Park 2026) is split.
    """
    items = []
    for m in CHUNK_RE.finditer(raw):
        chunk = m.group()
        if m.start() < 8:
            if split := TRAILING_JUDGEMENT_RE.match(chunk):
                items += [("label", split[1]), ("judgement", split[2])]
            else:
                items.append(("label", chunk))
        elif set(chunk.lower().split()) <= JUDGEMENT_WORDS:
            items.append(("judgement", chunk))
        else:
            items.append(("reason", chunk))
    return items


def parse_overview(lines: list[str]) -> list[dict]:
    """Areas in report order: {area, label, group, judgement, reason}.

    Blocks are separated by blank lines, section headings and page footers. In each
    line the label starts at the left edge, the judgement is recognised by its words,
    and the rest (further right) is the reason. Only blocks inside a section count:
    the intro text above the first heading is skipped, unless the Overview has no
    headings at all: then every block counts and the group comes from default_group().
    """
    has_headings = any(raw.strip() in SECTIONS for raw in lines)
    areas: list[dict] = []
    block: list[tuple[str, str]] = []  # (kind, text) for the lines of one area
    group: str | None = None

    def verdict_of(items: list[tuple[str, str]]) -> str | None:
        return JUDGEMENTS.get(" ".join(t for k, t in items if k == "judgement").lower())

    def close_block() -> None:
        verdict = verdict_of(block)
        label = " ".join(t for k, t in block if k == "label")
        if label and verdict and (group or not has_headings):
            key = area_key(label)
            reason = " ".join(t for k, t in block if k == "reason")
            areas.append(
                {
                    "area": key,
                    "label": label,
                    "group": group or default_group(key),
                    "judgement": verdict,
                    "reason": reason,
                }
            )
        block.clear()

    for raw in lines:
        heading = raw.strip()
        is_break = not heading or heading in SECTIONS or FOOTER_LINE_RE.match(raw)
        if is_break:
            if block:
                close_block()
            if heading in SECTIONS:
                group = SECTIONS[heading]
            continue
        items = classify_line(raw)
        # No blank line between two areas (Makarewa 2026): a line with a judgement,
        # after the block already has a whole one, starts the next area
        if verdict_of(block) and any(k == "judgement" for k, _ in items):
            close_block()
        block.extend(items)
    if block:
        close_block()
    return areas


def parse_pdf(path: Path) -> dict:
    text = pdf_text(path)
    footer = FOOTER_DATE_RE.findall(text)
    count = next((m for r in AREA_COUNT_RES if (m := r.search(text))), None)
    health = None
    i = text.find("Student health and safety")
    if i >= 0 and (m := HEALTH_RE.search(text, max(0, i - 400), i + 400)):
        health = m.group(1)[0].upper() + m.group(1)[1:].lower()
    areas = parse_overview(overview_lines(text))
    expected = int(count.group(1)) if count else None
    more = MORE_AREAS_RE.search(text)
    keys = [a["area"] for a in areas]
    names = set(keys)
    if expected is None:
        count_ok = len(areas) >= MIN_AREAS_WITHOUT_COUNT and all(default_group(k) for k in keys)
    elif more:
        # ERO's template sometimes keeps "more than 14 areas because reading and
        # writing are reported separately" when they aren't (Orere School 2026)
        count_ok = len(areas) >= int(more.group(1))
    else:
        # ...and sometimes forgets it when they are (Wesley Primary 2026: 15 areas)
        separate = {"reading", "writing"} <= names
        count_ok = len(areas) == expected or (separate and len(areas) == expected + 1)
    return {
        "report_date": datetime.strptime(footer[0], "%d %B %Y").date() if footer else None,
        "health_safety": health,
        "area_count": expected,
        "areas": areas,
        "ok": count_ok and len(set(keys)) == len(keys) and all(a["group"] for a in areas),
    }


# --------------------------------------------------------------------------- import
def read_school(moe: int) -> tuple[list[dict], list[dict]]:
    """(review rows, area rows with their review url) for one saved school page."""
    html = gzip.decompress((OUT / "pages" / f"{moe}.html.gz").read_bytes()).decode("utf-8")
    older, pdf_hrefs = parse_page(html)
    reviews, areas = [], []
    h2 = H2_SCHOOL_REPORT_RE.search(html)
    for href in pdf_hrefs:
        file_name = urllib.parse.unquote(href.rsplit("/", 1)[-1])
        pdf_file = OUT / "pdf" / f"{moe}-{file_name}"
        if not pdf_file.exists():
            continue  # not downloaded yet
        url = BASE + urllib.parse.quote(href)
        title = text_of(h2.group(1)) if h2 else "School Report"
        parsed = parse_pdf(pdf_file)
        reviews.append(
            {
                "format": "school_report",
                "title": title,
                "month": month_of(title),
                "date": parsed["report_date"],
                "url": url,
                "health": parsed["health_safety"],
                "area_count": parsed["area_count"],
                "status": "ok" if parsed["ok"] else "failed",
            }
        )
        if parsed["ok"]:
            areas += [{**a, "url": url, "position": n} for n, a in enumerate(parsed["areas"], 1)]
    for r in older:
        reviews.append(
            {
                "format": "older",
                "title": r["title"],
                "month": r["month"],
                "date": None,
                "url": r["url"],
                "health": None,
                "area_count": None,
                "status": "not_applicable",
            }
        )
    return reviews, areas


def check(moe: int) -> None:
    reviews, areas = read_school(moe)
    for r in reviews:
        print({k: v for k, v in r.items() if k != "url"})
    for a in areas:
        print(f"  {a['group']:10} {a['label'][:38]:38} {a['judgement']:20} {a['reason'][:50]}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", type=int, metavar="MOE", help="print one school, no import")
    args = parser.parse_args()
    if args.check:
        check(args.check)
        return

    saved = sorted(int(p.name.split(".")[0]) for p in (OUT / "pages").glob("*.html.gz"))
    if not saved:
        sys.exit("STOP: no saved pages. Run python -m etl.schools.fetch_ero first.")
    with connect() as conn:  # one transaction
        ids = dict(
            conn.execute(
                "SELECT moe_number, id FROM school_directory WHERE status <> 'closed'"
            ).fetchall()
        )
        conn.execute("DELETE FROM school_ero_reviews")  # judgements go too (CASCADE)
        counts = {"schools": 0, "older": 0, "school_report": 0}
        failed = []
        for moe in saved:
            if moe not in ids:
                continue
            reviews, areas = read_school(moe)
            counts["schools"] += 1
            review_ids = {}
            for r in reviews:
                row = conn.execute(
                    """
                    INSERT INTO school_ero_reviews (school_id, format, title, report_month,
                        report_date, url, health_safety, parse_status, area_count)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (school_id, url) DO NOTHING
                    RETURNING id
                    """,
                    (
                        ids[moe],
                        r["format"],
                        r["title"],
                        r["month"],
                        r["date"],
                        r["url"],
                        r["health"],
                        r["status"],
                        r["area_count"],
                    ),
                ).fetchone()
                if row:
                    review_ids[r["url"]] = row[0]
                counts[r["format"]] += 1
                if r["status"] == "failed":
                    failed.append(moe)
            with conn.cursor() as cur:
                cur.executemany(
                    """
                    INSERT INTO school_ero_judgements (review_id, area, area_group, judgement,
                        reason, label, position)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    [
                        (
                            review_ids[a["url"]],
                            a["area"],
                            a["group"],
                            a["judgement"],
                            a["reason"],
                            a["label"],
                            a["position"],
                        )
                        for a in areas
                        if a["url"] in review_ids
                    ],
                )
        update_data_source(
            conn,
            "ero_reviews",
            f"pages saved for {len(saved)} schools",
            counts["older"] + counts["school_report"],
        )
    print(
        f"Done: {counts['schools']} schools; {counts['school_report']} new-format reports "
        f"({len(failed)} not parsed), {counts['older']} older reports."
    )
    if failed:
        print("  Not parsed (check with --check MOE):", failed[:30])


if __name__ == "__main__":
    main()
