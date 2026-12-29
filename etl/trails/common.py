"""Helpers shared by the KiwiTrail import scripts (etl/trails/).

The sources are GeoJSON files (DOC, OpenStreetMap), a CSV (LINZ gazetteer), a
Shapefile (Stats NZ) and GeoTIFF tiles (LINZ 8 m elevation). All are already in
WGS84 (EPSG:4326), and the trail_* tables keep it (see db/migrations/007_trails.sql).

GeoJSON pattern: Python reads the file, COPY puts every feature into a temporary
staging table (its properties as jsonb, its geometry as GeoJSON text), and one
INSERT ... SELECT turns that into the real table with plain SQL casts. So the
mapping "source property -> column" is one readable SQL statement per table.
"""

import json
from pathlib import Path

import psycopg

STAGING = "_stg_geojson"

# A date like "Tue, 02 Dec 2025 08:34:14 GMT" -> timestamp in UTC (the columns
# have no time zone, as in the old app).
DOC_DATE = "((({})::timestamptz) AT TIME ZONE 'UTC')"


def stage_geojson(conn: psycopg.Connection, path: str) -> int:
    """Load a GeoJSON file into the temporary table _stg_geojson:
    fid (feature order, from 1), p (properties, jsonb), geom (geometry, 4326).
    Returns the number of features."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    conn.execute(
        f"""CREATE TEMP TABLE {STAGING} (fid integer PRIMARY KEY, p jsonb, g text)
            ON COMMIT DROP"""
    )
    with conn.cursor().copy(f"COPY {STAGING} (fid, p, g) FROM STDIN") as copy:
        for fid, feature in enumerate(data["features"], start=1):
            geometry = feature.get("geometry")
            copy.write_row(
                (fid, json.dumps(feature.get("properties") or {}),
                 json.dumps(geometry) if geometry else None)
            )  # fmt: skip
    conn.execute(f"ALTER TABLE {STAGING} ADD COLUMN geom geometry")
    conn.execute(f"UPDATE {STAGING} SET geom = ST_SetSRID(ST_GeomFromGeoJSON(g), 4326)")
    count = len(data["features"])
    print(f"Read {count} features from {Path(path).name}")
    return count


def empty_table(conn: psycopg.Connection, table: str) -> None:
    """Remove all rows and restart the id counter, so a rebuild gives ids 1, 2, 3...
    CASCADE also empties tables that point to it (routes and 3D lines -> tracks)."""
    conn.execute(f"TRUNCATE {table} RESTART IDENTITY CASCADE")


def check_count(table: str, count: int, expected: range) -> None:
    """Stop (and undo everything) if a count looks wrong: probably the wrong file."""
    if count not in expected:
        raise SystemExit(
            f"{table}: {count} rows, expected {expected.start}-{expected.stop - 1}. "
            "Is this the right file? Nothing was changed."
        )
    print(f"{table}: {count} rows")
