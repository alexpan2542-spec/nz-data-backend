"""Fill the elevation columns of trail_track_route and build trail_track_3d.

Usage (after import_tracks and import_dem_index; needs the DEM tiles on disk):
    .venv/bin/python -m etl.trails.build_elevation

For every route (one line of a track):
  1. Length in metres, measured in NZTM (EPSG:2193), because degrees aren't metres.
  2. A sample point every 10 m along the line (0, 10, 20 ... m, plus the end).
  3. The height at each point from the LINZ 8 m elevation tiles: the first tile
     (by id) that covers the point and has a value there; rounded to whole metres.
     Points in the sea or outside the tiles have no height (NULL).
Then:
  - trail_track_route: length_m, elev_min, elev_max, elevation_profile (the heights
    in order, for the height chart) and elevation_step_m = 10.
  - trail_track_3d: the same points as a 3D line (longitude, latitude, height; 0 when
    the height is unknown), for the 3D view. Only routes with 2 or more points.
A route that touches no tile at all (e.g. the Chatham Islands, which the DEM doesn't
cover) keeps an empty profile and gets no 3D line.

How: PostGIS makes the sample points; GDAL's command-line tool `gdallocationinfo`
reads the heights, one run per tile with all of that tile's points. About 1.1 million
points for 11,000 km of tracks: a few minutes.
"""

import json
import math
import subprocess
import sys
from pathlib import Path

from etl.common import connect

STEP_M = 10
NZTM = 2193


def sample_distances(length_m: float, step_m: int = STEP_M) -> list[float]:
    """0, 10, 20 ... metres along the line, plus the end (unless it falls on a step)."""
    if length_m <= 0:
        return [0.0]
    distances: list[float] = list(range(0, math.floor(length_m), step_m))
    if not distances or distances[-1] != round(length_m):
        distances.append(length_m)
    return distances


def read_heights(tif: str, points: list[tuple[float, float]]) -> list[float | None]:
    """The tile's value at each (longitude, latitude); None outside the tile or where
    the tile has no data (sea)."""
    info = json.loads(
        subprocess.run(["gdalinfo", "-json", tif], check=True, capture_output=True).stdout
    )
    nodata = info["bands"][0].get("noDataValue")
    stdin = "".join(f"{x!r} {y!r}\n" for x, y in points)
    out = subprocess.run(
        ["gdallocationinfo", "-valonly", "-geoloc", tif],
        input=stdin, check=True, capture_output=True, text=True,
    ).stdout.splitlines()  # fmt: skip
    if len(out) != len(points):
        raise SystemExit(f"{tif}: asked for {len(points)} heights, got {len(out)}")
    heights: list[float | None] = []
    for line in out:
        value = float(line) if line.strip() else None
        if value is None or math.isnan(value) or value == nodata:
            heights.append(None)
        else:
            heights.append(value)
    return heights


def main() -> None:
    with connect() as conn:
        conn.execute(
            """
            CREATE TEMP TABLE _routes ON COMMIT DROP AS
            SELECT r.id AS route_id, ST_Transform(r.geom, %(nztm)s) AS g,
                   ST_Length(ST_Transform(r.geom, %(nztm)s)) AS len,
                   EXISTS (SELECT 1 FROM trail_nz_8m_dem d
                           WHERE ST_Intersects(d.geom, r.geom)) AS has_tiles
            FROM trail_track_route r
            """,
            {"nztm": NZTM},
        )
        routes = conn.execute(
            "SELECT route_id, len FROM _routes WHERE has_tiles ORDER BY route_id"
        ).fetchall()
        print(f"{len(routes)} routes with elevation tiles")

        # 1-2. sample points: distances here (same rule as the old app), points in SQL.
        # length_m is rounded in Python, like the old app (round half to even).
        conn.execute(
            """CREATE TEMP TABLE _samples (route_id bigint, seq integer, dist float8,
                   pt geometry(Point, 4326), elev integer,
                   PRIMARY KEY (route_id, seq)) ON COMMIT DROP"""
        )
        conn.execute(
            "CREATE TEMP TABLE _lengths (route_id bigint, length_m integer) ON COMMIT DROP"
        )
        with conn.cursor().copy("COPY _samples (route_id, seq, dist) FROM STDIN") as copy:
            for route_id, length in routes:
                for seq, dist in enumerate(sample_distances(length)):
                    copy.write_row((route_id, seq, dist))
        with conn.cursor().copy("COPY _lengths (route_id, length_m) FROM STDIN") as copy:
            for route_id, length in routes:
                copy.write_row((route_id, round(length)))
        conn.execute(
            """
            UPDATE _samples s
            SET pt = ST_Transform(ST_LineInterpolatePoint(
                         r.g, CASE WHEN r.len > 0 THEN LEAST(s.dist / r.len, 1) ELSE 0 END),
                     4326)
            FROM _routes r WHERE r.route_id = s.route_id
            """
        )
        conn.execute("CREATE INDEX ON _samples USING gist (pt)")
        conn.execute("ANALYZE _samples")
        total = conn.execute("SELECT count(*) FROM _samples").fetchone()[0]
        print(f"{total} sample points")

        # 3. heights, tile by tile. Tiles in id order: the first tile with a value wins.
        tiles = conn.execute(
            """SELECT id, name, file_path FROM trail_nz_8m_dem d
               WHERE EXISTS (SELECT 1 FROM _samples s WHERE ST_Intersects(d.geom, s.pt))
               ORDER BY id"""
        ).fetchall()
        missing = [name for _, name, path in tiles if not Path(path).is_file()]
        if missing:
            raise SystemExit(
                f"{len(missing)} tile files not found (e.g. {missing[0]}). Run "
                "import_dem_index with the folder where the tiles are. Nothing was changed."
            )
        heights: dict[tuple[int, int], int] = {}
        for i, (tile_id, name, path) in enumerate(tiles, start=1):
            rows = conn.execute(
                """SELECT s.route_id, s.seq, ST_X(s.pt), ST_Y(s.pt)
                   FROM _samples s JOIN trail_nz_8m_dem d ON ST_Intersects(d.geom, s.pt)
                   WHERE d.id = %s""",
                (tile_id,),
            ).fetchall()
            todo = [r for r in rows if (r[0], r[1]) not in heights]
            values = read_heights(path, [(r[2], r[3]) for r in todo]) if todo else []
            found = 0
            for (route_id, seq, _, _), value in zip(todo, values, strict=True):
                if value is not None:
                    heights[(route_id, seq)] = int(round(value))
                    found += 1
            print(f"[{i}/{len(tiles)}] {name}: {len(todo)} points, {found} heights")

        conn.execute(
            "CREATE TEMP TABLE _heights (route_id bigint, seq integer, elev integer) ON COMMIT DROP"
        )
        with conn.cursor().copy("COPY _heights FROM STDIN") as copy:
            for (route_id, seq), elev in heights.items():
                copy.write_row((route_id, seq, elev))
        conn.execute(
            """UPDATE _samples s SET elev = h.elev FROM _heights h
               WHERE h.route_id = s.route_id AND h.seq = s.seq"""
        )

        # 4. write the results
        conn.execute(
            """
            UPDATE trail_track_route r
            SET length_m = NULL, elev_min = NULL, elev_max = NULL,
                elevation_profile = '{}', elevation_step_m = %s
            """,
            (STEP_M,),
        )
        updated = conn.execute(
            """
            UPDATE trail_track_route r
            SET length_m = l.length_m, elev_min = x.lo, elev_max = x.hi,
                elevation_profile = x.profile
            FROM (SELECT route_id, min(elev) AS lo, max(elev) AS hi,
                         array_agg(elev ORDER BY seq) AS profile
                  FROM _samples GROUP BY route_id) x
            JOIN _lengths l USING (route_id)
            WHERE r.id = x.route_id
            """
        ).rowcount
        print(f"trail_track_route: {updated} routes with a profile")

        conn.execute("TRUNCATE trail_track_3d")
        lines = conn.execute(
            """
            INSERT INTO trail_track_3d
                (track_id, route_no, step_m, length_m, elev_min, elev_max, geom)
            SELECT r.track_id, r.route_no, %s, r.length_m, r.elev_min, r.elev_max,
                   ST_SetSRID(ST_MakeLine(
                       ST_MakePoint(ST_X(s.pt), ST_Y(s.pt), COALESCE(s.elev, 0))
                       ORDER BY s.seq), 4326)
            FROM trail_track_route r JOIN _samples s ON s.route_id = r.id
            GROUP BY r.id
            HAVING count(*) >= 2
            ORDER BY r.track_id, r.route_no
            """,
            (STEP_M,),
        ).rowcount
        print(f"trail_track_3d: {lines} lines")
    print("Done.")


if __name__ == "__main__":
    if len(sys.argv) != 1:
        sys.exit(__doc__)
    main()
