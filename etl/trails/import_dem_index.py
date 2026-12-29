"""Build trail_nz_8m_dem: an index of the elevation tiles (which file covers where).

Usage:
    .venv/bin/python -m etl.trails.import_dem_index \\
        ~/Downloads/lds-nz-8m-digital-elevation-model-2012-GTiff

The folder is LINZ "NZ 8m Digital Elevation Model (2012)" as GeoTIFF tiles, WGS84
(144 files, 15 GB). The tiles themselves stay on disk, outside the database: they are
far too big, and only build_elevation reads them. This table stores each tile's
outline and path, so build_elevation knows which file to open for a point.

The outline comes from GDAL's command-line tools, so no Python raster
library is needed.
"""

import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from etl.common import connect, update_data_source
from etl.trails.common import check_count, empty_table


def outline(tif: Path) -> str:
    """The tile's bounds as a WKT polygon, in EPSG:4326.

    GDAL's VRT output (an XML description of the file) prints the corner and pixel
    size with all 17 digits; gdalinfo rounds them, which moves the edges slightly."""
    vrt = subprocess.run(
        ["gdal_translate", "-q", "-of", "VRT", str(tif), "/vsistdout/"],
        check=True, capture_output=True, text=True,
    ).stdout  # fmt: skip
    root = ET.fromstring(vrt)
    srs = root.findtext("SRS") or ""
    if 'AUTHORITY["EPSG","4326"]]' not in srs.replace(" ", ""):  # old-style WKT
        sys.exit(f"{tif.name} is not in EPSG:4326; this script expects WGS84 tiles.")
    c, a, b, f, d, e = (float(v) for v in root.findtext("GeoTransform").split(","))
    width, height = int(root.get("rasterXSize")), int(root.get("rasterYSize"))
    left, top = c, f
    right = width * a + height * b + c  # the far corner, as GDAL/rasterio compute it
    bottom = width * d + height * e + f
    ring = [(right, bottom), (right, top), (left, top), (left, bottom), (right, bottom)]
    return "POLYGON((" + ",".join(f"{x!r} {y!r}" for x, y in ring) + "))"


def main(folder: str) -> None:
    tifs = sorted(Path(folder).expanduser().resolve().rglob("*.tif"))
    print(f"Found {len(tifs)} tiles in {folder}")
    rows = [(t.name, str(t), outline(t)) for t in tifs]

    with connect() as conn:
        empty_table(conn, "trail_nz_8m_dem")
        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO trail_nz_8m_dem (name, file_name, file_path, geom, area)
                SELECT %(name)s, %(name)s, %(path)s, g, ST_Area(g)  -- area in square degrees
                FROM ST_GeomFromText(%(wkt)s, 4326) g
                """,
                [{"name": n, "path": p, "wkt": w} for n, p, w in rows],
            )
        count = conn.execute("SELECT count(*) FROM trail_nz_8m_dem").fetchone()[0]
        check_count("trail_nz_8m_dem", count, range(100, 200))
        update_data_source(conn, "linz_dem_8m", "2012", count)
    print("Done.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
