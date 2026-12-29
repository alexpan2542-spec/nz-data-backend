"""Unit tests for the KiwiTrail import helpers (no database needed)."""

import pytest

from etl.trails.build_elevation import sample_distances
from etl.trails.build_track_ranges import parse_completion_time
from etl.trails.fetch_doc_pages import link_id
from etl.trails.rebuild_all import lost_keys


@pytest.mark.parametrize(
    ("length", "expected"),
    [
        (0, [0.0]),  # a line with no length: one point
        (0.4, [0.4]),  # shorter than a step: just the end
        (10.3, [0, 10.3]),  # start + end
        (20, [0, 10, 20]),  # the end is a step: not twice
        (25.6, [0, 10, 20, 25.6]),
        (30.2, [0, 10, 20, 30.2]),  # rounds to 30, but 30 isn't in range(0, 30)
    ],
)
def test_sample_distances(length, expected):
    """A point every 10 m plus the end, as the old KiwiTrail script did, so the
    profiles stay the same."""
    assert sample_distances(length) == expected


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (
            "https://www.doc.govt.nz/link/000a09c6dfde4dfeba62af4c7e6045ed.aspx",
            "000a09c6dfde4dfeba62af4c7e6045ed",
        ),
        (  # upper case and spaces around: the same file name
            " https://www.doc.govt.nz/link/000A09C6DFDE4DFEBA62AF4C7E6045ED.aspx ",
            "000a09c6dfde4dfeba62af4c7e6045ed",
        ),
        ("https://www.doc.govt.nz/parks-and-recreation/", None),  # not a short link
        ("https://example.com/link/000a09c6dfde4dfeba62af4c7e6045ed.aspx", None),  # not DOC
        ("https://www.doc.govt.nz/link/../../etc.aspx", None),  # never a path for a file name
    ],
)
def test_doc_link_id(url, expected):
    """The saved file is named after DOC's link id, so only a real DOC short link
    gives a name (and a strange URL can never become a path)."""
    assert link_id(url) == expected


# ---------- Track time ranges (build_track_ranges) ----------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # one amount
        ("2 hr", (120, 120)),
        ("45 min", (45, 45)),
        ("1 hr 30 min", (90, 90)),
        ("1hr 30 min", (90, 90)),
        ("3 days", (4320, 4320)),  # a day = 1440 min, like the "Multi-day" chip
        ("15 m", (15, 15)),  # "m" is minutes in a walk's time
        ("1 hr 25 one way", (85, 85)),  # a bare number after hours = minutes
        ("4 hr and 30 min", (270, 270)),  # one amount, not two walks
        ("2+ days", (2880, 2880)),
        # a range
        ("2-3 hr", (120, 180)),
        ("2 – 3 hr", (120, 180)),
        ("2 to 3 hr", (120, 180)),
        ("2 or 3 hr one way", (120, 180)),
        ("20 and 45 mins one way", (20, 45)),
        ("1 hr 30 min - 2 hr", (90, 120)),
        ("1 hr to 3 hr 45 min", (60, 225)),
        ("Various from 2 - 7 hr", (120, 420)),
        # words after the time are fine
        ("2 hr return via same track", (120, 120)),
        ("15 min (one way)", (15, 15)),
        ("2 hr to the trig", (120, 120)),
        ("8 hr from SH6", (480, 480)),
        # several walks: shortest .. longest
        ("10 min | 45 min | 1 hr | 3 hr one way", (10, 180)),
        ("1 hr 15 min for Aparima Forks Hut, 3 hr for Spence", (75, 180)),
        ("30 min or 2 - 3 hr", (30, 180)),
        ("10 min and 1 hr", (10, 60)),
        (" Up 5–6 hr | down 3–4 hr", (180, 360)),
        # can't be read safely: None (the track only hides while a time filter is on)
        ("Nov-Apr: 7-8 hr | May-Oct: 9 hr", None),  # by season
        ("Up to 9 hr one way", None),  # no minimum
        ("Various times under 3 hr", None),
        ("2 hr plus 30-45 min side track", None),
        ("At your leisure", None),
        ("", None),
        (None, None),
    ],
)
def test_parse_completion_time(text, expected):
    assert parse_completion_time(text) == expected


def test_lost_keys():
    """rebuild_all's report: items whose key was there before the rebuild but not after."""
    before = {("track", "aa"): "Old Track", ("hut", "1"): "A Hut", ("hut", "2"): "B Hut"}
    after = {("track", "aa"): "Old Track (renamed)", ("hut", "2"): "B Hut", ("hut", "3"): "New"}
    assert lost_keys(before, after) == ["hut 1: A Hut"]
    assert lost_keys(before, before) == []
