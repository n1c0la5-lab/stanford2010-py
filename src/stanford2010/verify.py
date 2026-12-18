"""Compare stem positions with a declared area (``sfr verify``).

Each stem is *inside* (on or within the declared area), at the *edge* (outside, but no
farther than the tolerance) or *outside* (farther than the tolerance). Distances are
metres in the UTM zone of the stems. Stems without a position are counted separately and
never treated as inside.

The harvester is an independent witness for where the wood was cut; this check says
nothing about ownership or legality (see README).
"""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .area import (
    DEFAULT_COMPUTED_RADIUS_M,
    DEFAULT_REACH_RADIUS_M,
    DEFAULT_TIP_RADIUS_M,
    StemPositions,
    centroid,
    project,
    radius_for,
    require_area_extra,
    transformers,
    utm_epsg,
)
from .errors import StanfordAreaError

INSIDE = "inside"
EDGE = "edge"
OUTSIDE = "outside"
_COLORS = {EDGE: "#ef6c00", OUTSIDE: "#c62828"}


@dataclass(frozen=True, slots=True)
class StemCheck:
    key: str
    file: str
    lon: float
    lat: float
    source: str
    status: str
    distance_m: float
    tolerance_m: float


def _geometries(node: Any, where: str, out: list[Any]) -> None:
    kind = node.get("type") if isinstance(node, dict) else None
    if kind == "FeatureCollection":
        for i, feat in enumerate(node.get("features") or []):
            _geometries(feat, f"{where} feature {i}", out)
    elif kind == "Feature":
        geom = node.get("geometry")
        if geom is None:
            raise StanfordAreaError(f"{where}: feature without geometry")
        _geometries(geom, where, out)
    elif kind in ("Polygon", "MultiPolygon"):
        out.append((where, node))
    else:
        raise StanfordAreaError(
            f"{where}: unsupported GeoJSON type {kind!r}; the declared area must be "
            "Polygon or MultiPolygon (alone, in a Feature or in a FeatureCollection)"
        )


def load_declared(path: Path) -> list[tuple[str, dict[str, Any]]]:
    """GeoJSON geometries (Polygon/MultiPolygon) of a declared-area file, with a label each."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except OSError as exc:
        raise StanfordAreaError(f"{path.name}: cannot read file: {exc.strerror or exc}") from exc
    except ValueError as exc:
        raise StanfordAreaError(f"{path.name}: not valid JSON: {exc}") from exc
    out: list[Any] = []
    _geometries(data, path.name, out)
    if not out:
        raise StanfordAreaError(f"{path.name}: contains no polygon")
    return list(out)


def _check_range(coords: Any, where: str) -> None:
    if isinstance(coords, list) and coords and isinstance(coords[0], int | float):
        lon, lat = coords[0], coords[1]
        if abs(lon) > 180 or abs(lat) > 90:
            raise StanfordAreaError(
                f"{where}: position [{lon}, {lat}] is not [longitude, latitude] in degrees; "
                "if the file uses another coordinate system, name it with --crs (e.g. EPSG:3844)"
            )
    elif isinstance(coords, list):
        for c in coords:
            _check_range(c, where)


def declared_transformer(crs: str, epsg: int) -> Any:
    """Transformer from the declared area's system (x = easting) to the UTM zone ``epsg``."""
    from pyproj import CRS, Transformer
    from pyproj.exceptions import CRSError

    try:
        source = CRS.from_user_input(crs)
    except CRSError as exc:
        raise StanfordAreaError(f"unknown coordinate system {crs!r} (expected EPSG:n)") from exc
    if not (source.is_projected or source.is_geographic):
        raise StanfordAreaError(f"{crs!r} is not a map projection or a geographic system")
    return Transformer.from_crs(source, epsg, always_xy=True)


def verify_positions(
    positions: StemPositions,
    declared: Sequence[tuple[str, dict[str, Any]]],
    tolerance: float | None = None,
    tip_radius: float = DEFAULT_TIP_RADIUS_M,
    reach_radius: float = DEFAULT_REACH_RADIUS_M,
    computed_radius: float = DEFAULT_COMPUTED_RADIUS_M,
    crs: str | None = None,
) -> dict[str, Any]:
    """Compare every positioned stem with the union of the declared polygons.

    ``tolerance`` (metres) overrides the default, which is the radius of the stem's
    position source (``tip_radius``, ``computed_radius`` or ``reach_radius``).
    ``crs`` names the system of the declared area (default: WGS84 as in RFC 7946);
    coordinates are read as [easting, northing] or [longitude, latitude].
    Returns the summary dict with ``checks`` (list of :class:`StemCheck`) added.
    """
    require_area_extra()
    import shapely
    from shapely.geometry import Point, shape

    if tolerance is not None and tolerance < 0:
        raise StanfordAreaError("tolerance must not be negative")
    if not positions.points:
        raise StanfordAreaError(
            f"no stem has a position ({positions.total} stem(s), "
            f"{positions.without_coordinate} without coordinate): nothing to compare"
        )
    epsg = utm_epsg(*centroid(positions.points))
    fwd, _ = transformers(epsg)

    to_utm = fwd if crs is None else declared_transformer(crs, epsg)
    polys = []
    for where, geom in declared:
        if crs is None:
            _check_range(geom.get("coordinates"), where)
        poly = shape(geom)
        if not poly.is_valid:
            raise StanfordAreaError(
                f"{where}: declared area is not a valid polygon (e.g. self-intersection); "
                "fix it first, it is not repaired silently"
            )
        metric = project(poly, to_utm)
        if not all(map(math.isfinite, metric.bounds)):
            raise StanfordAreaError(f"{where}: coordinates do not fit the system {crs or 'WGS84'}")
        polys.append(metric)
    area = shapely.union_all(polys)

    checks: list[StemCheck] = []
    for p in positions.points:
        x, y = fwd.transform(p.lon, p.lat)
        dist = float(area.distance(Point(x, y)))  # 0.0 inside or on the boundary
        tol = (
            tolerance
            if tolerance is not None
            else radius_for(p.source, tip_radius, reach_radius, computed_radius)
        )
        status = INSIDE if dist == 0.0 else EDGE if dist <= tol else OUTSIDE
        checks.append(StemCheck(p.key, p.file, p.lon, p.lat, p.source, status, round(dist, 2), tol))

    count = {s: sum(1 for c in checks if c.status == s) for s in (INSIDE, EDGE, OUTSIDE)}
    return {
        "stems_total": positions.total,
        "stems_with_coordinate": len(checks),
        "stems_without_coordinate": positions.without_coordinate,
        "inside": count[INSIDE],
        "edge": count[EDGE],
        "outside": count[OUTSIDE],
        "max_distance_m": max((c.distance_m for c in checks), default=0.0),
        "tolerance_m": (
            tolerance
            if tolerance is not None
            else {
                "crane_tip": tip_radius,
                "crane_tip_computed": computed_radius,
                "machine": reach_radius,
                "other": reach_radius,
            }
        ),
        "declared_polygons": len(declared),
        "declared_crs": crs or "WGS84",
        "declared_area_ha": round(area.area / 10_000.0, 6),
        "projection": f"EPSG:{epsg}",
        "source_files": positions.files,
        "passed": count[OUTSIDE] == 0,
        "checks": checks,
    }


def findings_geojson(result: dict[str, Any]) -> dict[str, Any]:
    """FeatureCollection with the stems that are not inside (edge and outside)."""
    feats = [
        {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [c.lon, c.lat]},
            "properties": {
                "stem_key": c.key,
                "file": c.file,
                "status": c.status,
                "distance_m": c.distance_m,
                "tolerance_m": c.tolerance_m,
                "coordinate_source": c.source,
                "marker-color": _COLORS[c.status],
            },
        }
        for c in result["checks"]
        if c.status != INSIDE
    ]
    return {
        "type": "FeatureCollection",
        "stems_with_coordinate": result["stems_with_coordinate"],
        "stems_without_coordinate": result["stems_without_coordinate"],
        "features": feats,
    }


def summary_json(result: dict[str, Any]) -> dict[str, Any]:
    """The result without the raw checks, plus the list of findings (edge and outside)."""
    out = {k: v for k, v in result.items() if k != "checks"}
    out["findings"] = [
        {
            "stem_key": c.key,
            "file": c.file,
            "status": c.status,
            "distance_m": c.distance_m,
            "tolerance_m": c.tolerance_m,
            "coordinate_source": c.source,
        }
        for c in result["checks"]
        if c.status != INSIDE
    ]
    return out
