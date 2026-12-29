# ruff: noqa: E501  (the sample HTML page has long lines, like real pages)
"""Unit tests for the DOC page parser (no database, no network).

The HTML below copies the STRUCTURE of DOC's pages (tags, classes, attributes) with
made-up text, so the tests don't depend on DOC's wording and don't store it.
"""

import pytest

from etl.trails.html_tree import build_tree
from etl.trails.parse_doc_pages import parse_page, photo_url, read_credit

# ---------- html_tree ----------


def test_text_keeps_words_apart_and_tidies_spaces():
    root = build_tree("<div><p><strong>20.2 km</strong>&nbsp;one way</p><p>Second</p></div>")
    assert root.find("div").text() == "20.2 km one way Second"


def test_a_stray_end_tag_does_not_close_the_wrong_element():
    root = build_tree("<div id='a'><p>one</span> two</p><p>three</p></div>")
    assert [p.text() for p in root.find("div").find_all("p")] == ["one two", "three"]


def test_script_text_is_not_page_text():
    assert build_tree("<div>Hi<script>var x = 1;</script></div>").find("div").text() == "Hi"


# ---------- photo credits and licences ----------


def credit(html: str):
    return read_credit(build_tree(html))


@pytest.mark.parametrize(
    ("html", "expected"),
    [
        ('<b>Image: </b> <a href="/footer-links/copyright/">DOC</a>', ("DOC", "doc", None)),
        (  # a named photographer, DOC's licence
            '<b>Image: </b> Jo Smith | <a href="/footer-links/copyright/">DOC</a>',
            ("Jo Smith / DOC", "doc", None),
        ),
        (
            '<b>Image: </b> Ann Lee | <a href="https://creativecommons.org/licenses/by-nc/4.0/">'
            "Creative Commons</a>",
            ("Ann Lee", "cc-by-nc-4.0", "https://creativecommons.org/licenses/by-nc/4.0/"),
        ),
        ("<b>Image: </b> Sam Fox &#169;", ("Sam Fox", "copyright", None)),
        (  # the © after the "|", with the name as a link to a blog
            '<b>Image: </b> <a href="http://blog.example">Kim Ng</a> <span> | &copy;</span>',
            ("Kim Ng", "copyright", None),
        ),
        (
            "<b>Image: </b> Tom Ray - Own work, CC BY-SA 4.0",
            ("Tom Ray - Own work", "cc-by-sa-4.0", None),
        ),
        ("<b>Image: </b> Only A Name", ("Only A Name", "unknown", None)),
        ("<b>Image: </b> ", (None, "unknown", None)),
    ],
)
def test_photo_licence_from_caption(html, expected):
    assert credit(html) == expected


def test_photo_url_is_the_original_file():
    assert photo_url("/thumbs/hero/contentassets/abc/x-1920.jpg") == (
        "https://www.doc.govt.nz/contentassets/abc/x-1920.jpg"
    )
    assert (
        photo_url("/contentassets/abc/y.jpg") == "https://www.doc.govt.nz/contentassets/abc/y.jpg"
    )


# ---------- a whole page ----------

PAGE = """<!DOCTYPE html><html><head>
<meta property="og:url" content="https://www.doc.govt.nz/parks/test-hut/" />
<meta property="idio:_TypeShortName" content="TrackAndWalkProfilePage">
</head><body>
<section class="doc-main-layout__hero">
 <div class="hero group has-image">
  <div class="hero__top-caption">
   <doc-image-caption caption="The hut in spring">
    <div class="hide-content"> <span><b>Image: </b></span> Jo Smith |
     <a href="/footer-links/copyright/">DOC</a> </div>
   </doc-image-caption>
  </div>
  <picture><img class="hero__image" alt="A small hut" src="/thumbs/hero/contentassets/a1/hut.jpg"/></picture>
  <doc-page-title id="main-heading">Test Track</doc-page-title>
  <doc-content-box><p>Located in <a class="where-park" href="/p/">Test Forest Park</a>
   in the <a class="where-region" href="/r/">Test Region</a> region</p></doc-content-box>
 </div>
</section>
<main>
 <doc-alerts type="individual" guid="1234-abcd" sticky-header=true alert-title="Test" />
 <doc-call-to-action button-text="Book online" link="/book/test/"></doc-call-to-action>
 <doc-introduction-text> A short made-up walk. </doc-introduction-text>
 <div class="doc-key-details group">
  <doc-single-category category-name="DistanceType" icon="One way" use-mapper>
   <template #description><p><strong>3 km</strong> one way</p></template>
  </doc-single-category>
  <doc-single-category header="Seasonal restrictions" icon="exclamation-point">
   <template #description><p>No fires. <a href="/know-before-you-go/fires/">Check fire bans</a>
    before you go.</p></template>
  </doc-single-category>
  <doc-single-category header="Dog access" category-name="DogsAllowed" icon="Dogs0">
   <template #description><div> No dogs.
    <a href="/know-before-you-go/pets-on-conservation-land">Other pets rules.</a></div></template>
  </doc-single-category>
  <doc-multi-category header="Access" :categories='[{"name":"Car","description":"Car"},{"name":"Walk","description":"Walk in"}]'></doc-multi-category>
 </div>
 <doc-tabs><doc-image-carousel>
  <doc-fancy-image src="/contentassets/a1/view.jpg"
   caption="The view Image: Ann Lee | &lt;a href=&quot;https://creativecommons.org/licenses/by/4.0/&quot;&gt;Creative Commons&lt;/a&gt;">
   <doc-image alt="A wide view" src="/thumbs/gallery/contentassets/a1/view.jpg"></doc-image>
  </doc-fancy-image>
  <doc-fancy-image src="/contentassets/a1/hut.jpg" caption="The hut again Image: DOC">
   <doc-image alt="Same as the hero" src="/thumbs/gallery/contentassets/a1/hut.jpg"></doc-image>
  </doc-fancy-image>
 </doc-image-carousel></doc-tabs>
 <div class="overview-free-text"><div class="highlighted-box">
  <h3>Road closed in June</h3><ul><li>Use the north entrance.</li></ul>
 </div></div>
 <div id="subpages"><doc-accordion>
  <doc-accordion-item header-text="Description">
   <div class="block textblock"><ul><li><strong>Great views</strong></li><li><strong>Easy grade</strong></li></ul>
   <p>Made-up paragraph one.</p>
   <h3>Track description</h3><p>Made-up paragraph two.</p>
   <p><iframe src="https://video.example"></iframe></p>
   <p><a href="/tracks/other-walk/">Other Walk</a></p></div>
  </doc-accordion-item>
  <doc-accordion-item header-text="Getting there">
   <p>Drive to the end of the road.</p>
   <h3>Huts on this track</h3>
   <ul class="profileRepeater"><li>
    <doc-park-rec-link-tile link="/huts/test-hut/" title="Test Hut" location="Test Forest Park"
     intro="A made-up hut.">
     <template #img=""><doc-image src="/thumbs/large/link/abc.aspx"></doc-image></template>
     <template #info1=""><span><b>Duration:</b> 2 hr</span></template>
     <template #info2=""><span><b>Difficulty:</b> Easy</span></template>
    </doc-park-rec-link-tile></li></ul>
  </doc-accordion-item>
 </doc-accordion></div>
 <doc-generic-contacts-panel><template #content>
  <p><strong>Test Visitor Centre</strong></p>
  <table><tr><td><strong>Phone:</strong></td><td><span>+64 3 000 0000</span></td></tr>
  <tr><td><strong>Hours:</strong></td><td><a href="/visitor-centres/test/">Hours and services</a></td></tr></table>
 </template></doc-generic-contacts-panel>
</main></body></html>"""


@pytest.fixture(scope="module")
def page():
    return parse_page(PAGE, "abc123", "2026-12-26T10:00:00+00:00")


def test_page_basics(page):
    assert page.page_type == "track"
    assert page.url == "https://www.doc.govt.nz/parks/test-hut/"
    assert (page.name, page.place, page.region) == ("Test Track", "Test Forest Park", "Test Region")
    assert page.intro == "A short made-up walk."
    assert page.booking_url == "https://www.doc.govt.nz/book/test/"
    assert page.alerts_guid == "1234-abcd"  # alerts themselves aren't on the page


def test_photos_hero_first_and_no_duplicates(page):
    assert [p.url.rsplit("/", 1)[-1] for p in page.photos] == ["hut.jpg", "view.jpg"]
    hero, view = page.photos
    assert (hero.caption, hero.credit, hero.licence) == (
        "The hut in spring",
        "Jo Smith / DOC",
        "doc",
    )
    assert (view.caption, view.alt, view.credit, view.licence) == (
        "The view",
        "A wide view",
        "Ann Lee",
        "cc-by-4.0",
    )


def test_key_facts(page):
    facts = {f.label: f for f in page.key_facts}
    assert facts["Distance"].text == "3 km one way"  # label from the category
    # A link inside a sentence stays; the general "other pets" link goes
    assert facts["Seasonal restrictions"].text == "No fires. Check fire bans before you go."
    assert facts["Dog access"].text == "No dogs."
    assert facts["Access"].items == ["Car", "Walk"]


def test_highlights_move_out_of_the_description(page):
    assert page.highlights == ["Great views", "Easy grade"]
    assert page.sections[0].blocks[0].text == "Made-up paragraph one."


def test_sections_become_blocks(page):
    description, getting_there = page.sections
    assert [(b.kind, b.text) for b in description.blocks] == [
        ("paragraph", "Made-up paragraph one."),
        ("heading", "Track description"),
        ("paragraph", "Made-up paragraph two."),  # the video paragraph is dropped
        ("link", "Other Walk"),
    ]
    assert description.blocks[-1].url == "https://www.doc.govt.nz/tracks/other-walk/"
    # "Huts on this track" had only tiles: they moved to related, the heading went
    assert [b.text for b in getting_there.blocks] == ["Drive to the end of the road."]


def test_related_items_keep_their_heading(page):
    (hut,) = page.related
    assert hut.group == "Huts on this track"
    assert (hut.title, hut.url) == ("Test Hut", "https://www.doc.govt.nz/huts/test-hut/")
    assert hut.facts == {"Duration": "2 hr", "Difficulty": "Easy"}
    assert hut.thumbnail_url == "https://www.doc.govt.nz/thumbs/large/link/abc.aspx"


def test_notices_and_contact(page):
    (notice,) = page.notices
    assert notice.title == "Road closed in June"
    assert notice.blocks[0].items == ["Use the north entrance."]
    assert page.contact.name == "Test Visitor Centre"
    assert page.contact.phone == "+64 3 000 0000"
    assert page.contact.hours_url == "https://www.doc.govt.nz/visitor-centres/test/"
