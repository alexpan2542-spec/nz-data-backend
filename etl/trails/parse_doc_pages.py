"""Read the saved DOC pages (fetch_doc_pages) into structured data for the detail page.

Usage (after fetch_doc_pages):
    .venv/bin/python -m etl.trails.parse_doc_pages          # all pages -> report + JSONL
    .venv/bin/python -m etl.trails.parse_doc_pages --show <link id>   # one page as JSON

Step 2 of the DOC pages import (PLAN.md). It never contacts DOC: it reads
data/raw/doc_pages/*.html.gz and writes data/processed/doc_pages.jsonl (one page per
line), which step 3 loads into the database. Re-run it freely after fixing a rule.

What a DOC item page holds, and where (checked on track, hut and campsite pages):
    name, place, region    the hero: <doc-page-title>, a.where-park, a.where-region
    intro                  <doc-introduction-text>
    photos                 the hero <img> + its <doc-image-caption>; the "Photos" tab
                           (<doc-image-carousel> of <doc-fancy-image>, each with a caption)
    key_facts              <div class="doc-key-details">: <doc-single-category> (one
                           fact) and <doc-multi-category> (a list, as JSON)
    notices                <div class="highlighted-box"> above the sections
    sections               <doc-accordion-item header-text="..."> with h3/h4, p, ul
    related                <doc-park-rec-link-tile> ("Tracks to this hut", ...)
    contact                <doc-generic-contacts-panel>: visitor centre name and phone

Not on the page: ALERTS. <doc-alerts guid="..."> is filled in by DOC's JavaScript from
/api/, which robots.txt asks us not to use. We keep the guid and link to DOC's page.

Photo licences come from each caption (DOC's copyright page):
    "Image: DOC"                        -> doc        (CC BY 4.0, credit DOC)
    "Image: Name | Creative Commons"    -> cc-by-4.0, cc-by-nc-4.0... (from the link)
    "Image: Name ©"                     -> copyright  (never shown: needs the owner's OK)
    no caption                          -> unknown    (decided in step 4)
"""

import argparse
import gzip
import json
import re
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from urllib.parse import urljoin

from pydantic import BaseModel

from etl.common import DATA_DIR
from etl.trails.html_tree import Node, build_tree, clean

BASE = "https://www.doc.govt.nz"
RAW = DATA_DIR / "raw" / "doc_pages"
OUT = DATA_DIR / "processed" / "doc_pages.jsonl"

PAGE_TYPES = {
    "TrackAndWalkProfilePage": "track",
    "HutProfilePage": "hut",
    "CampsiteProfilePage": "campsite",
}

# Facts with no header on the page get a label from their category or icon
FACT_LABELS = {
    "DistanceType": "Distance",
    "distance": "Distance",
    "bunk-beds": "Bunks",
    "camping": "Sites",
}


# ---------- The output: what one DOC page becomes ----------


class Photo(BaseModel):
    url: str  # the original file: https://www.doc.govt.nz/contentassets/.../x.jpg
    alt: str | None
    caption: str | None  # "Descent from Red Crater"
    credit: str | None  # "DOC", "Kim Turia"
    licence: str  # doc | cc-by-4.0 | cc-by-nc-4.0 | ... | copyright | unknown
    licence_url: str | None


class KeyFact(BaseModel):
    label: str | None  # "Category", "Distance"
    icon: str | None  # DOC's icon name: "Basic-bivvies", "One way", "Dogs0"
    category: str | None  # DOC's category name: "HutCategory", "Difficulty"
    text: str | None  # "20.2 km one way"
    items: list[str] = []  # a multi-category: ["Car", "Campervan"]


class Block(BaseModel):
    kind: Literal["heading", "subheading", "paragraph", "list", "link"]
    text: str | None = None
    items: list[str] = []  # for a list
    url: str | None = None  # for a link


class Section(BaseModel):
    title: str  # "Getting there"
    blocks: list[Block]


class Notice(BaseModel):
    title: str | None
    blocks: list[Block]


class RelatedItem(BaseModel):
    group: str | None  # the heading above it: "Tracks to this hut"
    title: str
    url: str
    place: str | None
    intro: str | None
    facts: dict[str, str]  # {"Duration": "8-10 hr return", "Difficulty": "Advanced"}
    thumbnail_url: str | None


class Contact(BaseModel):
    name: str | None
    phone: str | None
    hours_url: str | None  # the visitor centre's page (email is hidden from robots: skipped)


class DocPage(BaseModel):
    link_id: str
    url: str | None  # the real page (og:url)
    doc_type: str | None  # DOC's page type: "HutProfilePage"
    page_type: Literal["track", "hut", "campsite", "other"]
    name: str | None
    place: str | None  # "Tongariro National Park"
    region: str | None  # "Central North Island"
    intro: str | None
    booking_url: str | None
    alerts_guid: str | None  # DOC's id for the live alerts (not on the page)
    photos: list[Photo]
    key_facts: list[KeyFact]
    highlights: list[str]  # tracks: the bold bullets at the top of "Description"
    notices: list[Notice]
    sections: list[Section]
    related: list[RelatedItem]
    contact: Contact | None
    fetched_at: str | None  # when fetch_doc_pages saved the page (ISO)


# ---------- Small helpers ----------


def absolute(href: str | None) -> str | None:
    """'/parks-and-recreation/...' -> 'https://www.doc.govt.nz/parks-and-recreation/...'.
    None for anchors ('#fees') and anything that isn't http(s)."""
    if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
        return None
    url = urljoin(BASE + "/", href.strip())
    return url if url.startswith(("http://", "https://")) else None


def text_or_none(node: Node | None) -> str | None:
    if node is None:
        return None
    return node.text() or None


def meta(root: Node, prop: str) -> str | None:
    node = root.find("meta", property=prop)
    return clean(node.get("content") or "") or None if node else None


# ---------- Photos ----------

# "/thumbs/hero/contentassets/..." -> "/contentassets/..." (the original, any size later)
THUMB_PREFIX = re.compile(r"^/thumbs/[a-z]+(?=/contentassets/)")
CC_LINK = re.compile(r"creativecommons\.org/(licenses|publicdomain)/([a-z-]+)/(\d\.\d)", re.I)


# "CC BY 4.0", "CC BY-NC-SA 2.0" written as text
CC_TEXT = re.compile(r"\bCC[ -](BY(?:[ -](?:NC|SA|ND))*)[ -](\d\.\d)\b", re.I)


def photo_url(src: str | None) -> str | None:
    if not src:
        return None
    return absolute(THUMB_PREFIX.sub("", src.strip()))


def read_credit(node: Node | None) -> tuple[str | None, str, str | None]:
    """A caption's credit part -> (credit, licence, licence_url).

    'Image: DOC'                              -> ('DOC', 'doc', None)
    'Image: Jo Smith | <a copyright>DOC</a>'  -> ('Jo Smith / DOC', 'doc', None)
    'Image: Ben Naley | <a cc/by-nc/4.0>...'  -> ('Ben Naley', 'cc-by-nc-4.0', url)
    'Image: Janice Chen ©', 'Image: Jo Smith | ©'  -> (name, 'copyright', None)
    """
    if node is None:
        return None, "unknown", None
    text = re.sub(r"^\s*(Image|Photo)s?\s*:\s*", "", node.text(), flags=re.I)
    credit = clean(text.split("|")[0]).strip(" ,.") or None

    for link in node.find_all("a"):
        href = link.get("href") or ""
        match = CC_LINK.search(href)
        if match:
            kind, code, version = match.groups()
            licence = "cc0" if kind.lower() == "publicdomain" else f"cc-{code.lower()}-{version}"
            return credit, licence, absolute(href)
    if "©" in text:  # "Name ©" or "Name | ©" (the © can come after the "|")
        return clean((credit or "").replace("©", "")) or None, "copyright", None
    match = CC_TEXT.search(text)  # "Mike Dickison - Own work, CC BY 4.0": no link
    if match:
        code, version = match.groups()
        licence = f"cc-{code.lower().replace(' ', '-')}-{version}"
        return clean(text[: match.start()]).strip(" ,.-|") or None, licence, None
    doc_link = any("/footer-links/copyright" in (a.get("href") or "") for a in node.find_all("a"))
    if credit in ("DOC", "Department of Conservation"):
        return "DOC", "doc", None
    if doc_link:  # "Jessica VanFleteren | DOC": a DOC photo by a named photographer
        return (f"{credit} / DOC" if credit else "DOC"), "doc", None
    return credit, "unknown", None


def hero_photo(root: Node) -> Photo | None:
    hero = root.find(cls="hero")
    if hero is None or not hero.has_class("has-image"):
        return None
    img = hero.find("img", cls="hero__image")
    url = photo_url(img.get("src")) if img else None
    if not url:
        return None
    caption_node = hero.find("doc-image-caption")
    credit, licence, licence_url = read_credit(
        caption_node.find(cls="hide-content") if caption_node else None
    )
    return Photo(
        url=url,
        alt=clean(img.get("alt") or "") or None,
        caption=clean(caption_node.get("caption") or "") or None if caption_node else None,
        credit=credit,
        licence=licence,
        licence_url=licence_url,
    )


def gallery_photos(root: Node) -> list[Photo]:
    """The "Photos" tab. Each caption is HTML in an attribute:
    'Red Crater Image: P Baxter | <a href="...cc by 4.0...">Creative Commons</a>'."""
    photos = []
    for fancy in root.find_all("doc-fancy-image"):
        url = photo_url(fancy.get("src"))
        if not url:
            continue
        caption_html = fancy.get("caption") or ""
        description, _, credit_html = caption_html.rpartition("Image:")
        if not _:  # no "Image:" in the caption: all of it is the description
            description, credit_html = caption_html, ""
        credit, licence, licence_url = (
            read_credit(build_tree(credit_html)) if credit_html.strip() else (None, "unknown", None)
        )
        img = fancy.find("doc-image")
        photos.append(
            Photo(
                url=url,
                alt=clean(img.get("alt") or "") or None if img else None,
                caption=build_tree(description).text() or None,
                credit=credit,
                licence=licence,
                licence_url=licence_url,
            )
        )
    return photos


def all_photos(root: Node) -> list[Photo]:
    """Hero first, then the gallery; the same file only once."""
    photos, seen = [], set()
    hero = hero_photo(root)
    for photo in ([hero] if hero else []) + gallery_photos(root):
        if photo.url not in seen:
            seen.add(photo.url)
            photos.append(photo)
    return photos


# ---------- Key facts ----------


def key_facts(root: Node) -> list[KeyFact]:
    box = root.find("div", cls="doc-key-details")
    if box is None:
        return []
    facts = []
    for node in box.iter():
        if node.tag == "doc-single-category":
            desc = node.find("template") or node
            # Drop the "Other pets on conservation land rules." link after the dog
            # rule: the same on every page, not a fact about this place. (Only that
            # link: others, like "Check rules and fire bans", are part of a sentence.)
            for a in desc.find_all("a"):
                if "pets-on-conservation-land" in (a.get("href") or "") and a.parent:
                    a.parent.children.remove(a)
            facts.append(
                KeyFact(
                    label=fact_label(node),
                    icon=node.get("icon"),
                    category=node.get("category-name"),
                    text=desc.text() or None,
                )
            )
        elif node.tag == "doc-multi-category":
            try:
                categories = json.loads(node.get(":categories") or "[]")
            except json.JSONDecodeError:
                categories = []
            items = [clean(c.get("name") or c.get("description") or "") for c in categories]
            facts.append(
                KeyFact(
                    label=fact_label(node),
                    icon=node.get("icon"),
                    category=node.get("category-name"),
                    text=None,
                    items=[i for i in items if i],
                )
            )
    return facts


def fact_label(node: Node) -> str | None:
    return (
        clean(node.get("header") or "")
        or FACT_LABELS.get(node.get("category-name") or "")
        or FACT_LABELS.get(node.get("icon") or "")
        or None
    )


# ---------- Text blocks (sections, notices) ----------

HEADINGS = {"h2": "heading", "h3": "heading", "h4": "subheading", "h5": "subheading"}
INLINE = {"a", "b", "strong", "em", "i", "span", "br", "sup", "sub", "abbr", "small", "u"}
SKIP = {"iframe", "script", "style", "doc-video-iframe-container", "img", "picture", "doc-map"}


class BlockReader:
    """Turns a part of the page into a flat list of Blocks, in page order. Related item
    tiles found on the way go into self.related, with the heading above them."""

    def __init__(self) -> None:
        self.related: list[RelatedItem] = []

    def read(self, container: Node, title: str | None = None) -> list[Block]:
        blocks: list[Block] = []
        self._last_heading = title
        self._walk(container, blocks)
        return drop_empty_headings(blocks)

    def _walk(self, node: Node, blocks: list[Block]) -> None:
        inline: list[Node | str] = []  # loose text + inline tags: one paragraph
        for child in node.children:
            if isinstance(child, str) or child.tag in INLINE:
                inline.append(child)
                continue
            self._flush(inline, blocks)
            inline = []
            self._element(child, blocks)
        self._flush(inline, blocks)

    def _flush(self, inline: list[Node | str], blocks: list[Block]) -> None:
        if not inline:
            return
        holder = Node("p")
        holder.children = inline
        self._paragraph(holder, blocks)

    def _element(self, node: Node, blocks: list[Block]) -> None:
        tag = node.tag
        if tag in SKIP:
            return
        if tag in HEADINGS:
            text = node.text()
            if text:
                blocks.append(Block(kind=HEADINGS[tag], text=text))
                self._last_heading = text
        elif tag == "p":
            self._paragraph(node, blocks)
        elif tag in ("ul", "ol"):
            tiles = node.find_all("doc-park-rec-link-tile")
            if tiles:
                self.related.extend(related_item(t, self._last_heading) for t in tiles)
                return
            items = [li.text() for li in node.elements() if li.tag == "li"]
            items = [i for i in items if i]
            if items:
                blocks.append(Block(kind="list", items=items))
        elif tag == "doc-park-rec-link-tile":
            self.related.append(related_item(node, self._last_heading))
        elif tag == "table":
            rows = []
            for tr in node.find_all("tr"):
                cells = [c.text() for c in tr.elements() if c.tag in ("td", "th")]
                cells = [c for c in cells if c]
                if cells:
                    rows.append(" – ".join(cells))
            if rows:
                blocks.append(Block(kind="list", items=rows))
        else:  # div, section, template, custom elements: look inside
            self._walk(node, blocks)

    def _paragraph(self, node: Node, blocks: list[Block]) -> None:
        text = node.text()
        if not text:
            return
        links = node.find_all("a")
        # A paragraph that is only one link ("Book online") is a link block
        if len(links) == 1 and links[0].text() == text:
            url = absolute(links[0].get("href"))
            if url:
                blocks.append(Block(kind="link", text=text, url=url))
                return
        blocks.append(Block(kind="paragraph", text=text))


def drop_empty_headings(blocks: list[Block]) -> list[Block]:
    """Remove a heading with nothing under it (e.g. "Tracks to this hut", whose tiles
    moved to related): it is followed by a heading of the same or higher level, or
    by the end."""
    rank = {"heading": 1, "subheading": 2}
    kept: list[Block] = []
    for i, block in enumerate(blocks):
        if block.kind in rank:
            following = blocks[i + 1] if i + 1 < len(blocks) else None
            if following is None or (
                following.kind in rank and rank[following.kind] <= rank[block.kind]
            ):
                continue
        kept.append(block)
    return kept


def related_item(tile: Node, group: str | None) -> RelatedItem:
    facts = {}
    for span in tile.find_all("span"):
        label = span.find("b")
        if label is None:
            continue
        name = label.text().rstrip(":").strip()
        value = clean(span.text()[len(label.text()) :])
        if name and value:
            facts[name] = value
    image = tile.find("doc-image")
    return RelatedItem(
        group=group,
        title=clean(tile.get("title") or ""),
        url=absolute(tile.get("link")) or "",
        place=clean(tile.get("location") or "") or None,
        intro=clean(tile.get("intro") or "") or None,
        facts=facts,
        thumbnail_url=absolute(image.get("src")) if image else None,
    )


def take_highlights(sections: list[Section], subpages: Node | None) -> list[str]:
    """Tracks: a list of bold bullets at the very top of "Description" is the highlights.
    It is moved out of the section (so it isn't shown twice)."""
    if not sections or not subpages or not sections[0].blocks:
        return []
    first = sections[0].blocks[0]
    item = subpages.find("doc-accordion-item")
    ul = item.find("ul") if item else None
    if first.kind != "list" or ul is None:
        return []
    lis = [li for li in ul.elements() if li.tag == "li"]
    all_bold = lis and all(
        (b := li.find("strong") or li.find("b")) is not None and b.text() == li.text() for li in lis
    )
    if not all_bold or [li.text() for li in lis] != first.items:
        return []
    sections[0].blocks.pop(0)
    return first.items


# ---------- The whole page ----------


def parse_page(html: str, link_id: str, fetched_at: str | None = None) -> DocPage:
    root = build_tree(html)
    doc_type = meta(root, "idio:_TypeShortName")
    page_type = PAGE_TYPES.get(doc_type or "", "other")
    reader = BlockReader()

    # Notices: highlighted boxes above the sections
    notices = []
    overview = root.find(cls="overview-free-text")
    for box in overview.find_all(cls="highlighted-box") if overview else []:
        heading = box.find("h3") or box.find("h4")
        title = text_or_none(heading)
        blocks = reader.read(box)
        if blocks and title and blocks[0].text == title:
            blocks = blocks[1:]
        notices.append(Notice(title=title, blocks=blocks))

    # Sections: the accordion
    sections = []
    subpages = root.find(id="subpages")
    for item in subpages.find_all("doc-accordion-item") if subpages else []:
        title = clean(item.get("header-text") or "")
        blocks = reader.read(item, title)
        if title and blocks:
            sections.append(Section(title=title, blocks=blocks))
    highlights = take_highlights(sections, subpages) if page_type == "track" else []

    contact = None
    panel = root.find("doc-generic-contacts-panel")
    if panel:
        rows = {}
        for tr in panel.find_all("tr"):
            cells = [c for c in tr.elements() if c.tag in ("td", "th")]
            if len(cells) >= 2:
                rows[cells[0].text().rstrip(":").lower()] = cells[1]
        hours_link = rows["hours"].find("a") if "hours" in rows else None
        contact = Contact(
            name=text_or_none(panel.find("strong")),
            phone=text_or_none(rows.get("phone")),
            hours_url=absolute(hours_link.get("href")) if hours_link else None,
        )

    booking = root.find("doc-call-to-action")
    alerts = root.find("doc-alerts")
    return DocPage(
        link_id=link_id,
        url=meta(root, "og:url"),
        doc_type=doc_type,
        page_type=page_type,
        name=text_or_none(root.find("doc-page-title")),
        place=text_or_none(root.find("a", cls="where-park")),
        region=text_or_none(root.find("a", cls="where-region")),
        intro=text_or_none(root.find("doc-introduction-text")),
        booking_url=absolute(booking.get("link")) if booking else None,
        alerts_guid=alerts.get("guid") if alerts else None,
        photos=all_photos(root),
        key_facts=key_facts(root),
        highlights=highlights,
        notices=notices,
        sections=sections,
        related=reader.related,
        contact=contact,
        fetched_at=fetched_at,
    )


def parse_file(path: Path) -> DocPage:
    link_id = path.name.removesuffix(".html.gz")
    html = gzip.decompress(path.read_bytes()).decode("utf-8", "replace")
    fetched = datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat(timespec="seconds")
    return parse_page(html, link_id, fetched)


# ---------- Run ----------


def report(pages: list[DocPage], failed: list[tuple[str, str]]) -> None:
    """What the parser found, so a missed rule shows up as a low count."""
    n = len(pages)

    def share(count: int) -> str:
        return f"{count} ({100 * count / n:.0f}%)" if n else "0"

    print(f"Parsed {n} pages, {len(failed)} failed.")
    for link_id, error in failed[:5]:
        print(f"  FAILED {link_id}: {error}")
    print("Types:", dict(Counter(p.page_type for p in pages)))
    print("With a name:", share(sum(1 for p in pages if p.name)))
    print("With an intro:", share(sum(1 for p in pages if p.intro)))
    print("With key facts:", share(sum(1 for p in pages if p.key_facts)))
    print("With sections:", share(sum(1 for p in pages if p.sections)))
    print("With highlights (tracks):", share(sum(1 for p in pages if p.highlights)))
    print("With notices:", share(sum(1 for p in pages if p.notices)))
    print("With related items:", share(sum(1 for p in pages if p.related)))
    print("With a contact:", share(sum(1 for p in pages if p.contact and p.contact.name)))
    print("With a hero photo:", share(sum(1 for p in pages if p.photos)))
    print("With more than 1 photo:", share(sum(1 for p in pages if len(p.photos) > 1)))
    licences = Counter(ph.licence for p in pages for ph in p.photos)
    print("Photos by licence:", dict(licences.most_common()))
    print(
        "Most common sections:", Counter(s.title for p in pages for s in p.sections).most_common(12)
    )
    print(
        "Most common facts:", Counter(f.label for p in pages for f in p.key_facts).most_common(12)
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--show", metavar="LINK_ID", help="print one page as JSON")
    args = parser.parse_args()

    if args.show:
        path = RAW / f"{args.show}.html.gz"
        if not path.exists():
            sys.exit(f"No saved page {path}")
        print(parse_file(path).model_dump_json(indent=2))
        return

    files = sorted(RAW.glob("*.html.gz"))
    if not files:
        sys.exit(f"No saved pages in {RAW}: run etl.trails.fetch_doc_pages first.")
    pages: list[DocPage] = []
    failed: list[tuple[str, str]] = []
    for path in files:
        try:
            pages.append(parse_file(path))
        except Exception as e:  # one bad page must not stop the other 2,500
            failed.append((path.name, f"{type(e).__name__}: {e}"))

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8") as f:
        for page in pages:
            f.write(page.model_dump_json() + "\n")
    report(pages, failed)
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
