"""Rebuild all the trail_* tables from the source files, in the right order.

Usage:
    .venv/bin/python -m etl.trails.rebuild_all [DEM folder]

Reads the files in data/raw/kiwitrail/ (names in FILES; see etl/README.md for where
to download them). The DEM folder (15 GB of GeoTIFF tiles) defaults to
~/Downloads/lds-nz-8m-digital-elevation-model-2012-GTiff.

Each script is its own transaction, so if one fails, the tables before it are already
rebuilt and the rest keep their old data: fix the problem and run again.
About 2 minutes.

At the end it lists the items whose stable key (migration 015) is gone: DOC removed
them, or gave them a new link or asset id. Users' comments, ratings and saves point
to these keys, so they no longer show on any item.
"""

import sys
import time
from pathlib import Path

from etl.common import DATA_DIR, connect
from etl.trails import (
    build_elevation,
    build_search_index,
    build_track_ranges,
    build_weather_links,
    import_campsites,
    import_dem_index,
    import_gazetteer,
    import_huts,
    import_osm_facilities,
    import_regions,
    import_tracks,
    import_tracks_all,
    import_weather_stations,
)

RAW = DATA_DIR / "raw" / "kiwitrail"
DEFAULT_DEM = Path.home() / "Downloads" / "lds-nz-8m-digital-elevation-model-2012-GTiff"
FILES = {
    "regions": "statsnz-regional-council-2025-SHP.zip",
    "tracks": "DOC_Walking_Experiences.geojson",
    "tracks_all": "DOC_Tracks_EAM.geojson",
    "huts": "DOC_Huts.geojson",
    "campsites": "DOC_Campsites.geojson",
    "gazetteer": "gaz_csv.csv",
    "osm": "osm_resources.geojson",
}


# (type, key) -> name of every track, hut and campsite
ITEM_KEYS_SQL = """
    SELECT 'track', trail_item_key('track', source_page_url, NULL), name FROM trail_tracks
    UNION ALL
    SELECT 'hut', trail_item_key('hut', source_page_url, asset_id), name FROM trail_huts
    UNION ALL
    SELECT 'campsite', trail_item_key('campsite', source_page_url, asset_id), name
    FROM trail_campsites
"""


def item_keys() -> dict[tuple[str, str], str]:
    with connect() as conn:
        return {(kind, key): name for kind, key, name in conn.execute(ITEM_KEYS_SQL)}


def lost_keys(before: dict[tuple[str, str], str], after: dict[tuple[str, str], str]) -> list[str]:
    """The items that were there before the rebuild and are gone (by key), sorted,
    e.g. "hut 101234: Old Hut"."""
    return sorted(f"{kind} {key}: {before[kind, key]}" for kind, key in before.keys() - after)


def main(dem_folder: Path) -> None:
    missing = [name for name in FILES.values() if not (RAW / name).is_file()]
    if missing or not dem_folder.is_dir():
        sys.exit(f"Missing in {RAW}: {missing}" if missing else f"No DEM folder: {dem_folder}")

    f = {key: str(RAW / name) for key, name in FILES.items()}
    steps = [
        ("regions", lambda: import_regions.main(f["regions"])),
        ("tracks + routes", lambda: import_tracks.main(f["tracks"])),
        ("all DOC tracks", lambda: import_tracks_all.main(f["tracks_all"])),
        ("huts", lambda: import_huts.main(f["huts"])),
        ("campsites", lambda: import_campsites.main(f["campsites"])),
        ("gazetteer", lambda: import_gazetteer.main(f["gazetteer"])),
        ("OSM facilities", lambda: import_osm_facilities.main(f["osm"])),
        ("weather stations", import_weather_stations.main),  # needs the gazetteer
        ("weather links", build_weather_links.main),  # needs places + stations
        ("track time + length ranges", build_track_ranges.main),  # needs routes
        ("DEM tile index", lambda: import_dem_index.main(str(dem_folder))),
        ("elevation", build_elevation.main),  # needs routes + tile index
        # needs everything above, and the area tables (suburbs, districts; etl/areas)
        ("search index", build_search_index.main),
    ]
    keys_before = item_keys()
    start = time.monotonic()
    for i, (label, step) in enumerate(steps, start=1):
        print(f"\n=== {i}/{len(steps)} {label} ===")
        step()
    print(f"\nAll trail_* tables rebuilt in {time.monotonic() - start:.0f} s.")

    lost = lost_keys(keys_before, item_keys())
    if lost:
        print(f"\nWARNING: {len(lost)} item key(s) are gone; user data on them no longer shows:")
        print("\n".join(f"  {line}" for line in lost))
    else:
        print("Every item key from before is still there.")


if __name__ == "__main__":
    if len(sys.argv) > 2:
        sys.exit(__doc__)
    main(Path(sys.argv[1]).expanduser() if len(sys.argv) == 2 else DEFAULT_DEM)
