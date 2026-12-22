"""Harvest area from stem positions (``sfr area``).

Each stem becomes a circle around its position. The radius depends on where the position
comes from: the crane tip is (nearly) the stem location, the machine position only says
"the tree stood within crane reach". The circles are united, small gaps are closed
(buffer +gap, then -gap) and the result is written as an RFC 7946 polygon in WGS84.

All geometry is computed in a metric projection (UTM zone of the centroid of the stems),
never in degrees. ``shapely`` and ``pyproj`` are optional (extra ``[area]``) and imported
only when a function that needs them runs.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .errors import StanfordAreaError, StanfordAreaExtraError, StanfordError
from .model import CRANE_TIP, CRANE_TIP_COMPUTED, HarvestReport
from .reader import read_hpr

if TYPE_CHECKING:
    from pyproj import Transformer

#: Defaults of the spec (assumptions, reported in the result): GNSS error around the
#: crane tip; "tree stood within crane reach" for the machine position; gap closing.
DEFAULT_TIP_RADIUS_M = 5.0
DEFAULT_REACH_RADIUS_M = 10.0
DEFAULT_GAP_M = 5.0
#: A computed crane tip gets the machine radius until its error has been measured against
#: independently surveyed stumps; a smaller default would claim an accuracy nobody checked.
DEFAULT_COMPUTED_RADIUS_M = DEFAULT_REACH_RADIUS_M
#: 4 * 32 = 128 segments per circle: the polygon covers 99.84 % of the true circle.
_QUAD_SEGS = 32
_DECIMALS = 6
#: Simplification tolerance in metres; 1 cm costs < 0.2 % area on a 10 m circle.
_SIMPLIFY_M = 0.01


#: ISO 3166-1 alpha-2 codes (249 officially assigned), for ``--producer-country``.
_CODES = """
  AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE
  BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ CA CC CD
  CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM
  DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF
  GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU
  ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN
  KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME
  MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA
  NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM
  PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI
  SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK
  TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI
  VN VU WF WS YE YT ZA ZM ZW
"""
ISO_3166_ALPHA2 = frozenset(_CODES.split())


def require_area_extra() -> None:
    """Raise :class:`StanfordAreaExtraError` unless shapely >= 2 and pyproj are importable."""
    try:
        import pyproj  # noqa: F401
        import shapely  # noqa: F401
    except ImportError as exc:
        raise StanfordAreaExtraError(
            "this command needs the optional dependencies shapely and pyproj: "
            "pip install 'stanford2010[area]'"
        ) from exc


@dataclass(frozen=True, slots=True)
class StemPoint:
    """One stem position that goes into the area or the comparison."""

    key: str
    lon: float
    lat: float
    source: str
    file: str


@dataclass(slots=True)
class StemPositions:
    """Positions of one or more files. ``without_coordinate`` stems have no position."""

    points: list[StemPoint]
    total: int
    without_coordinate: int
    files: list[str]


def load_positions(files: Sequence[Path]) -> StemPositions:
    """Read files; the position of a stem is ``Stem.position``.

    A file that cannot be read raises (the caller must not build an area from the rest:
    that would silently shrink it).
    """
    reports: list[HarvestReport] = []
    for f in files:
        try:
            reports.append(read_hpr(f))
        except StanfordError as exc:
            raise StanfordAreaError(f"{f.name}: {exc}") from exc
    return positions_of(reports)


def positions_of(reports: Sequence[HarvestReport]) -> StemPositions:
    """Stem positions of reports that have already been read (``source`` names the file)."""
    points: list[StemPoint] = []
    total = without = 0
    for report in reports:
        for stem in report.stems:
            total += 1
            pos = stem.position
            if pos is None:
                without += 1
                continue
            points.append(StemPoint(stem.key, pos.lon, pos.lat, pos.source, report.source))
    return StemPositions(points, total, without, [r.source for r in reports])


def utm_epsg(lon: float, lat: float) -> int:
    """EPSG code of the UTM zone (326xx north, 327xx south) that contains the position."""
    if not (-180 <= lon <= 180 and -80 <= lat <= 84):
        raise StanfordAreaError(
            f"position lon={lon:.6f} lat={lat:.6f} is outside the UTM range "
            "(lon -180..180, lat -80..84); are latitude and longitude swapped?"
        )
    zone = min(int((lon + 180) // 6) + 1, 60)
    return (32600 if lat >= 0 else 32700) + zone


def centroid(points: Sequence[StemPoint]) -> tuple[float, float]:
    """Mean longitude/latitude (used only to choose the UTM zone)."""
    return (
        sum(p.lon for p in points) / len(points),
        sum(p.lat for p in points) / len(points),
    )


def transformers(epsg: int) -> tuple[Transformer, Transformer]:
    """(WGS84 -> UTM, UTM -> WGS84), both with x/y = lon/lat order."""
    from pyproj import Transformer

    fwd = Transformer.from_crs(4326, epsg, always_xy=True)
    inv = Transformer.from_crs(epsg, 4326, always_xy=True)
    return fwd, inv


def project(geom: Any, transformer: Transformer) -> Any:
    """Apply a pyproj transformer (x/y = lon/lat or easting/northing) to every vertex."""
    import numpy as np
    import shapely

    def _apply(coords: Any) -> Any:
        x, y = transformer.transform(coords[:, 0], coords[:, 1])
        return np.column_stack([x, y])

    return shapely.transform(geom, _apply)


def radius_for(
    source: str,
    tip_radius: float,
    reach_radius: float,
    computed_radius: float = DEFAULT_COMPUTED_RADIUS_M,
) -> float:
    """Radius by position source; any label that is not a crane tip gets ``reach_radius``."""
    if source == CRANE_TIP:
        return tip_radius
    return computed_radius if source == CRANE_TIP_COMPUTED else reach_radius


@dataclass(slots=True)
class AreaResult:
    geojson: dict[str, Any]
    area_ha: float
    parts: int
    properties: dict[str, Any] = field(default_factory=dict)


def _coords(poly: Any) -> list[list[list[float]]]:
    rings = [poly.exterior, *poly.interiors]
    return [[[round(x, _DECIMALS), round(y, _DECIMALS)] for x, y, *_ in r.coords] for r in rings]


def build_area(
    positions: StemPositions,
    tip_radius: float = DEFAULT_TIP_RADIUS_M,
    reach_radius: float = DEFAULT_REACH_RADIUS_M,
    gap: float = DEFAULT_GAP_M,
    producer_country: str | None = None,
    computed_radius: float = DEFAULT_COMPUTED_RADIUS_M,
) -> AreaResult:
    """Union of one circle per stem, gaps closed, as RFC 7946 Polygon/MultiPolygon."""
    require_area_extra()
    import shapely
    from shapely.geometry import MultiPolygon, Point, Polygon
    from shapely.geometry.polygon import orient

    if min(tip_radius, reach_radius, computed_radius) <= 0:
        raise StanfordAreaError("radii must be greater than 0")
    if gap < 0:
        raise StanfordAreaError("gap must not be negative")
    if producer_country is not None and producer_country not in ISO_3166_ALPHA2:
        raise StanfordAreaError(
            f"producer country {producer_country!r} is not an ISO 3166-1 alpha-2 code "
            "(two capital letters, e.g. NO; note: Greece is GR, not EL; United Kingdom is GB)"
        )
    if not positions.points:
        raise StanfordAreaError(
            f"no stem has a position ({positions.total} stem(s), "
            f"{positions.without_coordinate} without coordinate): cannot build an area"
        )

    clon, clat = centroid(positions.points)
    epsg = utm_epsg(clon, clat)
    fwd, inv = transformers(epsg)

    circles = []
    for p in positions.points:
        x, y = fwd.transform(p.lon, p.lat)
        r = radius_for(p.source, tip_radius, reach_radius, computed_radius)
        circles.append(Point(x, y).buffer(r, quad_segs=_QUAD_SEGS))
    geom = shapely.union_all(circles)
    if gap > 0:
        geom = geom.buffer(gap, quad_segs=_QUAD_SEGS).buffer(-gap, quad_segs=_QUAD_SEGS)
    # Drop redundant vertices (max. 1 cm shift, area change < 0.2 %).
    geom = shapely.make_valid(geom.simplify(_SIMPLIFY_M, preserve_topology=True))

    wgs = project(geom, inv)
    wgs = shapely.set_precision(wgs, 10**-_DECIMALS)  # 6 decimals, stays valid
    polys: list[Polygon] = [
        orient(part, 1.0)  # exterior counter-clockwise, holes clockwise (RFC 7946)
        for part in shapely.get_parts(wgs)
        if isinstance(part, Polygon) and not part.is_empty
    ]
    if not polys:
        raise StanfordAreaError("the area collapsed to nothing after cleaning; check the radii")
    polys.sort(key=lambda q: (q.exterior.coords[0][0], q.exterior.coords[0][1]))

    final = MultiPolygon(polys) if len(polys) > 1 else polys[0]
    if not final.is_valid:  # pragma: no cover - set_precision guarantees validity
        raise StanfordAreaError("internal error: resulting area is not a valid polygon")
    # Area of the published (rounded) geometry, measured in the metric projection.
    area_ha = round(project(final, fwd).area / 10_000.0, 6)

    geometry: dict[str, Any]
    if len(polys) == 1:
        geometry = {"type": "Polygon", "coordinates": _coords(polys[0])}
    else:
        geometry = {"type": "MultiPolygon", "coordinates": [_coords(q) for q in polys]}

    sources: dict[str, int] = {}
    for p in positions.points:
        sources[p.source] = sources.get(p.source, 0) + 1
    props: dict[str, Any] = {
        "area_ha": area_ha,
        "Area": area_ha,  # EU property name (hectares), same number
        "stems_total": positions.total,
        "stems_used": len(positions.points),
        "stems_without_coordinate": positions.without_coordinate,
        "tip_radius_m": tip_radius,
        "computed_radius_m": computed_radius,
        "reach_radius_m": reach_radius,
        "gap_m": gap,
        "position_sources": dict(sorted(sources.items())),
        "projection": f"EPSG:{epsg}",
        "source_files": positions.files,
        **({"ProducerCountry": producer_country} if producer_country else {}),
        "note": (
            "Derived from harvester stem positions with assumed radii; "
            "not a cadastral boundary and not a legal statement."
        ),
    }
    geojson = {
        "type": "FeatureCollection",
        "features": [{"type": "Feature", "geometry": geometry, "properties": props}],
    }
    return AreaResult(geojson, area_ha, len(polys), props)


_RAW = re.compile(r'"@@(-?\d+\.\d{6})@@"')


def _tokens(node: Any) -> Any:
    if isinstance(node, list):
        if node and isinstance(node[0], float):
            return [f"@@{c:.6f}@@" for c in node]
        return [_tokens(n) for n in node]
    return node


def dumps_geojson(doc: dict[str, Any]) -> str:
    """Compact JSON of an area GeoJSON with every coordinate written with exactly 6 decimals.

    ``json.dumps`` drops trailing zeros (11.228990 becomes 11.22899), which the EU check reads
    as only 5 decimals. The values do not change; only their spelling does.
    """
    copy = json.loads(json.dumps(doc))
    for feat in copy["features"]:
        feat["geometry"]["coordinates"] = _tokens(feat["geometry"]["coordinates"])
    return _RAW.sub(r"\1", json.dumps(copy, separators=(",", ":")))
