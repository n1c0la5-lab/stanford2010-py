"""Plain-Python geometry for the stage-2 tests, independent of shapely/pyproj.

Local equirectangular approximation around a reference latitude: good to ~0.1 % over the
few hundred metres the tests work with, which is far below the tolerances asserted.
"""

from __future__ import annotations

import math
from typing import Any

M_PER_DEG_LAT = 111_132.0


def m_per_deg_lon(lat: float) -> float:
    return 111_320.0 * math.cos(math.radians(lat))


def offset(lon: float, lat: float, east_m: float, north_m: float) -> tuple[float, float]:
    """Position ``east_m``/``north_m`` metres away from (lon, lat)."""
    return lon + east_m / m_per_deg_lon(lat), lat + north_m / M_PER_DEG_LAT


def ring_xy(ring: list[list[float]], lat0: float, lon0: float) -> list[tuple[float, float]]:
    return [((x - lon0) * m_per_deg_lon(lat0), (y - lat0) * M_PER_DEG_LAT) for x, y in ring]


def signed_area(pts: list[tuple[float, float]]) -> float:
    """Shoelace; > 0 for counter-clockwise rings."""
    return 0.5 * sum(
        x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1], strict=True)
    )


def polygon_area_m2(coords: list[list[list[float]]]) -> float:
    """Area of a GeoJSON Polygon (exterior minus holes) in m2."""
    lon0, lat0 = coords[0][0]
    outer = abs(signed_area(ring_xy(coords[0], lat0, lon0)))
    holes = sum(abs(signed_area(ring_xy(r, lat0, lon0))) for r in coords[1:])
    return outer - holes


def geometry_area_m2(geometry: dict[str, Any]) -> float:
    if geometry["type"] == "Polygon":
        return polygon_area_m2(geometry["coordinates"])
    return sum(polygon_area_m2(p) for p in geometry["coordinates"])


def rectangle(lon_min: float, lat_min: float, lon_max: float, lat_max: float) -> dict[str, Any]:
    """Counter-clockwise rectangle as GeoJSON Polygon geometry."""
    ring = [
        [lon_min, lat_min], [lon_max, lat_min], [lon_max, lat_max],
        [lon_min, lat_max], [lon_min, lat_min],
    ]  # fmt: skip
    return {"type": "Polygon", "coordinates": [ring]}
