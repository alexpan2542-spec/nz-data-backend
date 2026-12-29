"""Fill each track's time and length range, for the time and length filters.

Usage (after import_tracks; rebuild_all runs it):
    .venv/bin/python -m etl.trails.build_track_ranges
    .venv/bin/python -m etl.trails.build_track_ranges --unread   # list texts it can't read

Sets trail_tracks.time_min_minutes / time_max_minutes (from DOC's completion_time text)
and length_min_m / length_max_m (from the track's routes). Why ranges, and how a filter
uses them: migration 013 and PLAN.md ("KiwiTrail filters: design").

How the time text is read (checked on all 1,299 texts, 265 different shapes):
    "2 hr", "45 min", "1 hr 30 min", "3 days"        one amount        -> min = max
    "2-3 hr", "1 hr 30 min – 2 hr", "2 to 3 hr"      a range           -> min..max
    "... one way", "... return via same track",      words after it are fine (DOC's own
    "... to the trig", "(one way)"                   text is shown on the detail page)
    "10 min | 45 min | 1 hr", "20 min to the cove,   several walks     -> shortest..longest
     30 min to the point", "30 min or 1 hr"
    "1 hr 25" (= 1 hr 25 min), "15 m" (= 15 min), "2+ days" (= 2 days),
    "8 hr from SH6" (a digit inside a name is fine)
Anything else gives None (NULL): e.g. "Nov-Apr: 7-8 hr | May-Oct: 9 hr" (by season)
or "further 5-10 min". A wrong number is worse than no number: with NULL the track
only hides while a time filter is on, and its detail page still shows DOC's text.
"""

import re
import sys

from etl.common import connect

MINUTES = {"day": 1440, "hour": 60, "minute": 1}
UNITS = {
    "days": "day", "day": "day", "d": "day",
    "hours": "hour", "hour": "hour", "hrs": "hour", "hr": "hour", "h": "hour",
    "minutes": "minute", "minute": "minute", "mins": "minute", "min": "minute",
    "m": "minute",  # "15 m": a walk's time, not 15 metres (checked: 3 texts)
}  # fmt: skip
UNIT = r"(?:days?|d|hours?|hrs?|hr|h|minutes?|mins?|min|m)"
NUMBER = r"\d+(?:\.\d+)?"
# One amount: "2", "2 hr", "1.5hr", "30 mins". (?![a-z]): the unit is a whole word
AMOUNT = re.compile(rf"({NUMBER})\s*({UNIT})?(?![a-z])")
AMOUNTS = rf"(?:{NUMBER}\s*{UNIT}?(?![a-z])\s*)+"
# A part: [allowed first word] amounts [- amounts] [+] [words, no digits]
PART = re.compile(
    rf"^(?:(?:up|down|various(?: from)?|approx\.?|about|around|allow)\s*:?\s*)?"
    # tail: words, no numbers, except a digit inside a name like "SH6"
    rf"(?P<a>{AMOUNTS})(?:-\s*(?P<b>{AMOUNTS}))?\+?(?P<tail>(?:\D|(?<=[a-z])\d)*)$"
)
# "2 to 3 hr", "1 hr to 3 hr 45 min": "to" between amounts is a range ("2 hr to the
# trig" keeps its "to"). "2 or 3 hr", "20 and 45 min": "or"/"and" after a number with
# no unit is a range too; after a unit ("30 min or 2-3 hr") it separates two walks.
TO_RANGE = re.compile(rf"({NUMBER}\s*{UNIT}?)\s+to\s+(?={NUMBER})")
BARE_RANGE = re.compile(rf"({NUMBER})\s+(?:or|and)\s+(?={NUMBER})")
# "4 hr and 30 min": ONE amount (hours, then minutes), not two walks
HOURS_AND_MINUTES = re.compile(
    rf"(hours?|hrs?|hr|h)\s+and\s+(?={NUMBER}\s*(?:minutes?|mins?|min|m)(?![a-z]))"
)
# "2+ days", "4 + hrs": at least that much -> that amount
PLUS = re.compile(rf"({NUMBER})\s*\+\s*")
# Several walks in one text
SEPARATORS = re.compile(r"\s*(?:\||,|;|/|\bor\b|\band\b)\s*")


def side_minutes(text: str, default_unit: str | None) -> float | None:
    """'1 hr 30 min' -> 90. A number with no unit takes `default_unit` if it stands
    alone ('2' in '2-3 hr'), or is minutes after hours ('1 hr 25')."""
    total, previous = 0.0, None
    amounts = AMOUNT.findall(text)
    for number, unit_word in amounts:
        unit = UNITS[unit_word] if unit_word else None
        if unit is None:
            if previous == "hour":
                unit = "minute"
            elif len(amounts) == 1 and default_unit:
                unit = default_unit
            else:
                return None
        total += float(number) * MINUTES[unit]
        previous = unit
    return total


def first_unit(text: str) -> str | None:
    for _, unit_word in AMOUNT.findall(text):
        if unit_word:
            return UNITS[unit_word]
    return None


def parse_part(text: str) -> tuple[int, int] | None:
    match = PART.match(text.strip())
    if not match:
        return None
    a, b = match["a"], match["b"]
    low = side_minutes(a, first_unit(b) if b else None)
    high = side_minutes(b, first_unit(a)) if b else low
    if not low or not high:
        return None
    low, high = sorted((low, high))
    return round(low), round(high)


def parse_completion_time(text: str | None) -> tuple[int, int] | None:
    """DOC's time text -> (min minutes, max minutes), or None if it can't be read."""
    if not text or not text.strip():
        return None
    s = text.lower().replace("–", "-").replace("—", "-").replace("(", " ").replace(")", " ")
    s = HOURS_AND_MINUTES.sub(r"\1 ", s)
    s = PLUS.sub(r"\1 ", s)
    s = TO_RANGE.sub(r"\1 - ", s)
    s = BARE_RANGE.sub(r"\1 - ", s)
    ranges = []
    for part in SEPARATORS.split(s):
        if not part.strip():
            continue
        parsed = parse_part(part)
        if parsed is None:
            return None  # one unreadable part: don't guess the whole range
        ranges.append(parsed)
    if not ranges:
        return None
    return min(r[0] for r in ranges), max(r[1] for r in ranges)


# Routes shorter than this are connectors (a link between two walks), not a walk
# anyone does on its own: they don't count for the shortest walk
CONNECTOR_M = 300

LENGTH_SQL = f"""
    UPDATE trail_tracks t
    SET length_min_m = r.min_m, length_max_m = r.max_m
    FROM (
        SELECT track_id,
               -- the shortest real walk; if every route is short, the shortest one
               round(COALESCE(min(m) FILTER (WHERE m >= {CONNECTOR_M}), min(m)))::integer AS min_m,
               round(sum(m))::integer AS max_m
        FROM (
            -- geography: metres on the earth (routes are stored in WGS84 degrees)
            SELECT track_id, ST_Length(geom::geography) AS m FROM trail_track_route
        ) lengths
        WHERE m > 0
        GROUP BY track_id
    ) r
    WHERE r.track_id = t.id
"""  # noqa: S608 (CONNECTOR_M is our constant, not user input)


def main() -> None:
    with connect() as conn:
        rows = conn.execute("SELECT id, completion_time FROM trail_tracks ORDER BY id").fetchall()
        unread = []
        values = []
        for track_id, text in rows:
            parsed = parse_completion_time(text)
            if parsed is None and text and text.strip():
                unread.append(text)
            values.append((parsed[0] if parsed else None, parsed[1] if parsed else None, track_id))

        conn.execute(
            "UPDATE trail_tracks SET time_min_minutes = NULL, time_max_minutes = NULL,"
            " length_min_m = NULL, length_max_m = NULL"
        )
        with conn.cursor() as cur:
            cur.executemany(
                "UPDATE trail_tracks SET time_min_minutes = %s, time_max_minutes = %s"
                " WHERE id = %s",
                values,
            )
        with_length = conn.execute(LENGTH_SQL).rowcount

        with_text = sum(1 for _, text in rows if text and text.strip())
        read = with_text - len(unread)
        print(f"Time: read {read} of {with_text} texts ({100 * read / with_text:.1f}%).")
        print(f"Length: {with_length} of {len(rows)} tracks (the rest have no routes).")
        if "--unread" in sys.argv:
            for text in sorted(set(unread)):
                print(f"  can't read: {text!r}")


if __name__ == "__main__":
    main()
