"""Build trail_campsites (DOC campsites).

Usage:
    .venv/bin/python -m etl.trails.import_campsites data/raw/kiwitrail/DOC_Campsites.geojson

The file is DOC "Campsites" (GeoJSON, WGS84 points). Yes/no fields become booleans:
"Yes", "true", "1"... -> true; anything else (also a missing value) -> false.
dogsAllowed is a sentence ("No dogs. ...", "Dogs on a leash only. ..."), not yes/no:
it becomes `dogs` (none / leash / permit / allowed, by trail_dogs_category() from
migration 010) and `dogs_note` (the whole text).
Run build_weather_links afterwards to fill niwa_weather_url.
"""

import sys

from etl.common import connect, update_data_source
from etl.trails.common import DOC_DATE, STAGING, check_count, empty_table, stage_geojson


def yes(prop: str) -> str:
    """SQL: a DOC yes/no property -> boolean (never NULL)."""
    return f"COALESCE(lower(trim(p->>'{prop}')) IN ('true', 't', '1', 'yes', 'y'), false)"


def warn_unknown_dogs(conn) -> None:
    """Print the dog sentences that got no category, so a new DOC wording is
    noticed (and added to trail_dogs_category) instead of silently becoming NULL."""
    rows = conn.execute(
        """
        SELECT left(dogs_note, 60), count(*) FROM trail_campsites
        WHERE dogs IS NULL AND dogs_note IS NOT NULL AND dogs_note <> 'Not Applicable'
        GROUP BY 1 ORDER BY 2 DESC
        """
    ).fetchall()
    for note, n in rows:
        print(f"  warning: {n} campsite(s) with an unknown dog rule: {note!r}")


def main(path: str) -> None:
    with connect() as conn:
        stage_geojson(conn, path)
        empty_table(conn, "trail_campsites")
        count = conn.execute(
            f"""
            INSERT INTO trail_campsites
                (source_objectid, asset_id, global_id, name, place, region,
                 introduction, thumbnail_url, source_page_url, campsite_category,
                 number_of_powered_sites, number_of_unpowered_sites,
                 bookable, free, has_alerts, facilities, activities, dogs, dogs_note,
                 access, landscape, location_string, x, y, date_loaded_to_gis, geom)
            SELECT (p->>'OBJECTID')::bigint, (p->>'assetId')::bigint,
                   (p->>'GlobalID')::uuid, p->>'name', p->>'place', p->>'region',
                   p->>'introduction', p->>'introductionThumbnail', p->>'staticLink',
                   p->>'campsiteCategory',
                   (p->>'numberOfPoweredSites')::integer,
                   (p->>'numberOfUnpoweredSites')::integer,
                   {yes("bookable")}, {yes("free")}, {yes("hasAlerts")},
                   p->>'facilities', p->>'activities',
                   trail_dogs_category(p->>'dogsAllowed'), nullif(trim(p->>'dogsAllowed'), ''),
                   p->>'access', p->>'landscape', p->>'locationString',
                   (p->>'x')::double precision, (p->>'y')::double precision,
                   {DOC_DATE.format("p->>'dateLoadedToGIS'")}, geom
            FROM {STAGING}
            WHERE GeometryType(geom) IN ('POINT', 'MULTIPOINT')
            ORDER BY fid
            """
        ).rowcount
        check_count("trail_campsites", count, range(200, 1000))
        warn_unknown_dogs(conn)
        update_data_source(conn, "doc_campsites", None, count)
    print("Done.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
