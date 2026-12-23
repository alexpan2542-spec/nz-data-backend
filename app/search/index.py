"""Builds the search index: everything the search box can find, in one download.

Why one download instead of a search request per keystroke: the list is small (about
2,600 schools + 2,200 suburbs, ~100 kB gzipped), so the frontend loads it once and
filters it in the browser. Results then appear instantly, with no debounce and no slow
or out-of-order responses. (Addresses are far too many for this: NZ has about 2 million.)
"""

from sqlalchemy import RowMapping
from sqlalchemy.orm import Session

from app.schools.years import Taught, year_range
from app.search import repository
from app.search.schemas import SearchGroup, SearchIndex, SearchItem, SearchTag


# --------------------------------------------------------------------- tags and text
def make_subtitle(*parts: str | None) -> str:
    """Join the non-empty parts, skipping repeats: ("Frankton", "Hamilton") ->
    "Frankton, Hamilton"; (None, "Hamilton") -> "Hamilton"; ("Taupō", "Taupō") -> "Taupō"."""
    seen: list[str] = []
    for part in parts:
        if part and part not in seen:
            seen.append(part)
    return ", ".join(seen)


def year_tag(school_type: str, taught: Taught = (None, None)) -> SearchTag:
    """ "Full Primary" -> Years 1–8; "Secondary (Year 9-15)" -> Years 9–13.
    Types without year levels (e.g. "Specialist School") are shown as they are."""
    years = year_range(school_type, taught)
    if years is None:
        return SearchTag(kind="years", value="other", label=school_type)
    first, last = years
    return SearchTag(kind="years", value=f"{first}-{last}", label=f"Years {first}–{last}")


def authority_tag(authority: str | None) -> SearchTag | None:
    """MoE authority -> a word new families understand. "State" schools are NZ's free
    public schools; "State : Integrated" ones are public too but have a special (often
    religious) character."""
    if authority is None:
        return None
    if authority == "State":
        value, label = "public", "Public"
    elif authority.startswith("State : Integrated"):
        value, label = "state_integrated", "State-integrated"
    elif authority.startswith("Private"):
        value, label = "private", "Private"
    elif authority == "Charter School":
        value, label = "charter", "Charter"
    else:
        value, label = "other", authority
    return SearchTag(kind="authority", value=value, label=label)


def zone_tag(has_zone_polygon: bool, has_enrolment_scheme: bool) -> SearchTag:
    """Same rules (and codes) as zone_status in /api/schools/{id}."""
    if has_zone_polygon:
        return SearchTag(kind="zone", value="zoned", label="Zoned")
    if has_enrolment_scheme:
        return SearchTag(kind="zone", value="written_only", label="Zone in writing")
    return SearchTag(kind="zone", value="no_zone", label="No zone")


def school_count(count: int) -> str:
    """1 -> "1 school"; 52 -> "52 schools"."""
    return f"{count} school{'' if count == 1 else 's'}"


# --------------------------------------------------------------------- groups
def school_item(r: RowMapping) -> SearchItem:
    tags = (
        year_tag(r["school_type"], (r["year_from"], r["year_to"])),
        authority_tag(r["authority"]),
        zone_tag(r["has_zone_polygon"], r["has_enrolment_scheme"]),
    )
    return SearchItem(
        id=r["id"],
        name=r["name"],
        # Many schools share a name across NZ (e.g. "St Joseph's School"),
        # so the subtitle always says where the school is.
        subtitle=make_subtitle(r["suburb"], r["city"]),
        lat=r["lat"],
        lng=r["lng"],
        tags=[t for t in tags if t],
    )


def area_item(r: RowMapping, subtitle: str) -> SearchItem:
    return SearchItem(
        id=r["id"],
        name=r["name"],
        subtitle=subtitle,
        lat=r["lat"],
        lng=r["lng"],
        bbox=(r["min_lng"], r["min_lat"], r["max_lng"], r["max_lat"]),
    )


def build_index(db: Session) -> SearchIndex:
    cities = [area_item(r, school_count(r["schools"])) for r in repository.districts(db)]
    suburbs = [area_item(r, r["town_city"] or "") for r in repository.suburbs(db)]
    schools = [school_item(r) for r in repository.open_schools(db)]
    return SearchIndex(
        groups=[
            SearchGroup(type="city", label="Cities & districts", items=cities),
            SearchGroup(type="suburb", label="Suburbs", items=suburbs),
            SearchGroup(type="school", label="Schools", items=schools),
        ]
    )
