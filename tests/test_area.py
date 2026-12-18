"""Stage 2: ``sfr area``. Expected values come from analytic geometry or from the
independent raster counter in this file, never from the code under test."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("shapely")
pytest.importorskip("pyproj")

import numpy as np

import geohelp
from conftest import DATA
from stanford2010 import StanfordAreaError, read_hpr
from stanford2010.area import (
    StemPoint,
    StemPositions,
    build_area,
    load_positions,
    utm_epsg,
)
from stanford2010.cli import main

XT = DATA / "HPR_V0303_MaxiXT_0116_20240424.hpr"
DEERE = DATA / "HPR_V0306_TimberMaticH_021015_20241119.hpr"
LON0, LAT0 = 11.2, 60.9  # Norway, UTM zone 32


def pts(coords: list[tuple[float, float]], source: str = "crane_tip") -> StemPositions:
    points = [StemPoint(f"s{i}", lon, lat, source, "t.hpr") for i, (lon, lat) in enumerate(coords)]
    return StemPositions(points, len(points), 0, ["t.hpr"])


def at(east: float, north: float) -> tuple[float, float]:
    return geohelp.offset(LON0, LAT0, east, north)


def area_m2(result: Any) -> float:
    return geohelp.geometry_area_m2(result.geojson["features"][0]["geometry"])


# --- synthetic, analytically known ---------------------------------------------------------
def test_single_point_is_a_circle_of_pi_r2() -> None:
    res = build_area(pts([at(0, 0)]), tip_radius=10.0)
    expected = math.pi * 10.0**2
    assert area_m2(res) == pytest.approx(expected, rel=0.01)  # plain-Python shoelace
    assert res.area_ha * 10_000 == pytest.approx(expected, rel=0.01)  # the number we publish
    assert res.geojson["features"][0]["geometry"]["type"] == "Polygon"


def test_two_far_points_give_multipolygon_with_two_parts() -> None:
    res = build_area(pts([at(0, 0), at(500, 0)]), tip_radius=10.0)
    geom = res.geojson["features"][0]["geometry"]
    assert geom["type"] == "MultiPolygon" and len(geom["coordinates"]) == 2 and res.parts == 2
    assert res.area_ha * 10_000 == pytest.approx(2 * math.pi * 100, rel=0.01)


def test_grid_of_separate_points_gives_n_circles() -> None:
    grid = [at(40.0 * i, 40.0 * j) for i in range(3) for j in range(3)]
    res = build_area(pts(grid), tip_radius=5.0)
    assert res.parts == 9
    assert res.area_ha * 10_000 == pytest.approx(9 * math.pi * 25, rel=0.01)


def test_overlapping_circles_give_the_lens_union() -> None:
    r, d = 10.0, 10.0
    lens = 2 * r * r * math.acos(d / (2 * r)) - (d / 2) * math.sqrt(4 * r * r - d * d)
    expected = 2 * math.pi * r * r - lens
    res = build_area(pts([at(0, 0), at(d, 0)]), tip_radius=r, gap=0.0)
    assert res.parts == 1
    assert res.area_ha * 10_000 == pytest.approx(expected, rel=0.01)


def test_gap_closing_merges_close_circles_only() -> None:
    # two circles r=5 with 1 m between them: closed by gap=5, not closed by gap=0
    close = pts([at(0, 0), at(11, 0)])
    assert build_area(close, tip_radius=5.0, gap=5.0).parts == 1
    assert build_area(close, tip_radius=5.0, gap=0.0).parts == 2
    # 30 m between the circles: stays two parts even with gap=5
    far = pts([at(0, 0), at(40, 0)])
    assert build_area(far, tip_radius=5.0, gap=5.0).parts == 2


def test_closing_does_not_change_a_lone_circle() -> None:
    a = build_area(pts([at(0, 0)]), tip_radius=5.0, gap=5.0).area_ha
    b = build_area(pts([at(0, 0)]), tip_radius=5.0, gap=0.0).area_ha
    assert a == pytest.approx(b, rel=0.005)


def test_radius_depends_on_position_source() -> None:
    p = at(0, 0)
    tip = build_area(pts([p], "crane_tip"), tip_radius=5.0, reach_radius=10.0).area_ha
    mach = build_area(pts([p], "machine"), tip_radius=5.0, reach_radius=10.0).area_ha
    assert tip * 10_000 == pytest.approx(math.pi * 25, rel=0.01)
    assert mach * 10_000 == pytest.approx(math.pi * 100, rel=0.01)


def test_result_is_where_the_stems_are_not_swapped_lat_lon() -> None:
    res = build_area(pts([at(0, 0)]), tip_radius=10.0)
    ring = res.geojson["features"][0]["geometry"]["coordinates"][0]
    lons = [c[0] for c in ring]
    lats = [c[1] for c in ring]
    assert min(lons) < LON0 < max(lons) and min(lats) < LAT0 < max(lats)
    assert (min(lons) + max(lons)) / 2 == pytest.approx(LON0, abs=2e-5)  # ~1 m
    assert (min(lats) + max(lats)) / 2 == pytest.approx(LAT0, abs=2e-5)


def test_area_is_metric_not_degrees() -> None:
    """At 60.9 N a buffer in degrees would be ~2x too narrow in east-west direction."""
    res = build_area(pts([at(0, 0)]), tip_radius=10.0)
    ring = geohelp.ring_xy(res.geojson["features"][0]["geometry"]["coordinates"][0], LAT0, LON0)
    xs = [x for x, _ in ring]
    ys = [y for _, y in ring]
    assert max(xs) - min(xs) == pytest.approx(20.0, rel=0.01)
    assert max(ys) - min(ys) == pytest.approx(20.0, rel=0.01)


def test_utm_zone_from_position() -> None:
    assert utm_epsg(11.2, 60.9) == 32632
    assert utm_epsg(-70.5, -33.4) == 32719
    assert utm_epsg(179.99, 10.0) == 32660
    with pytest.raises(StanfordAreaError, match="swapped"):
        utm_epsg(60.9, 91.0)


# --- GeoJSON validity ----------------------------------------------------------------------
def _rings(geom: dict[str, Any]) -> list[tuple[list[list[float]], bool]]:
    polys = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
    return [(ring, i == 0) for poly in polys for i, ring in enumerate(poly)]


def test_geojson_rings_closed_and_oriented_rfc7946(tmp_path: Path) -> None:
    # ring of 16 points around an empty middle -> polygon with a hole
    ring = [at(40 * math.cos(a), 40 * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 17)[:-1]]
    res = build_area(pts(ring), tip_radius=10.0, gap=0.0)
    geom = res.geojson["features"][0]["geometry"]
    rings = _rings(geom)
    assert len(rings) == 2, "expected exterior + hole"
    for coords, is_exterior in rings:
        assert coords[0] == coords[-1] and len(coords) >= 4
        s = geohelp.signed_area(geohelp.ring_xy(coords, LAT0, LON0))
        assert (s > 0) == is_exterior, "exterior counter-clockwise, holes clockwise"


def test_geojson_decimals_and_properties(tmp_path: Path) -> None:
    assert main(["area", str(XT), "--out", str(tmp_path)]) == 0
    text = (tmp_path / "area.geojson").read_text()
    assert not re.search(r"\d\.\d{7,}", text), "more than 6 decimals found"
    doc = json.loads(text)
    assert doc["type"] == "FeatureCollection" and len(doc["features"]) == 1
    props = doc["features"][0]["properties"]
    assert isinstance(props["area_ha"], float) and props["Area"] == props["area_ha"]
    assert props["stems_total"] == 59 and props["stems_used"] == 59
    assert props["stems_without_coordinate"] == 0
    assert (props["tip_radius_m"], props["reach_radius_m"], props["gap_m"]) == (5.0, 10.0, 5.0)
    assert props["position_sources"] == {"crane_tip": 59}
    for coords, _ in _rings(doc["features"][0]["geometry"]):
        assert coords[0] == coords[-1]
        assert all(-180 <= x <= 180 and -90 <= y <= 90 for x, y in coords)
        assert all(10 < x < 12 and 60 < y < 62 for x, y in coords)  # lon/lat, not lat/lon


# --- real files ----------------------------------------------------------------------------
def raster_union_ha(file: Path, tip: float, reach: float, step: float = 0.25) -> float:
    """Independent estimate: sample the plane on a grid, count cells within a radius of a stem."""
    pos = [s.position for s in read_hpr(file).stems if s.position]
    lat0 = float(np.mean([p.lat for p in pos]))
    lon0 = float(np.mean([p.lon for p in pos]))
    xy = np.array(
        [
            (
                (p.lon - lon0) * geohelp.m_per_deg_lon(lat0),
                (p.lat - lat0) * geohelp.M_PER_DEG_LAT,
                tip if p.source == "crane_tip" else reach,
            )
            for p in pos
        ]
    )
    xs = np.arange(xy[:, 0].min() - 12, xy[:, 0].max() + 12, step)
    ys = np.arange(xy[:, 1].min() - 12, xy[:, 1].max() + 12, step)
    gx, gy = np.meshgrid(xs, ys)
    inside = np.zeros(gx.shape, dtype=bool)
    for x, y, r in xy:
        inside |= (gx - x) ** 2 + (gy - y) ** 2 <= r * r
    return float(inside.sum() * step * step / 10_000.0)


@pytest.mark.parametrize(
    ("file", "pinned_ha", "n_stems", "source"),
    [
        # Pinned values (regression) and why they are plausible:
        # MaxiXT: 59 crane-tip positions spread over ~305 m x 39 m, circles r=5 m -> 0.25 ha
        # as union (raster estimate), 0.27 ha after closing gaps <= ~10 m wide.
        (XT, 0.2701, 59, "crane_tip"),
        # TimberMatic H: 141 stems with machine position only (r=10 m); the machine moves along
        # a strip road, so the area is a corridor (~0.45 ha), not the bounding box (~3.3 ha).
        (DEERE, 0.4598, 141, "machine"),
    ],
)
def test_real_file_area_is_pinned_and_matches_independent_raster(
    file: Path, pinned_ha: float, n_stems: int, source: str
) -> None:
    positions = load_positions([file])
    assert positions.total == n_stems and len(positions.points) == n_stems
    assert {p.source for p in positions.points} == {source}
    closed = build_area(positions)
    unclosed = build_area(positions, gap=0.0)
    # without gap closing the result must equal the raster count of the circle union (1.5 %)
    assert unclosed.area_ha == pytest.approx(raster_union_ha(file, 5.0, 10.0), rel=0.015)
    # closing only adds area, and not more than a few percent... for these files <= 10 %
    assert unclosed.area_ha < closed.area_ha <= unclosed.area_ha * 1.10
    assert closed.area_ha == pytest.approx(pinned_ha, abs=0.003)
    # the published number is the area of the published polygon (plain-Python shoelace)
    geom = closed.geojson["features"][0]["geometry"]
    assert geohelp.geometry_area_m2(geom) / 10_000 == pytest.approx(closed.area_ha, rel=0.01)


def test_real_file_area_lies_around_the_stems() -> None:
    res = build_area(load_positions([XT]))
    geom = res.geojson["features"][0]["geometry"]
    lons = [c[0] for ring, _ in _rings(geom) for c in ring]
    lats = [c[1] for ring, _ in _rings(geom) for c in ring]
    stems = [s.position for s in read_hpr(XT).stems if s.position]
    assert min(lons) < min(p.lon for p in stems) and max(lons) > max(p.lon for p in stems)
    assert min(lats) < min(p.lat for p in stems) and max(lats) > max(p.lat for p in stems)
    # but not more than 10 m (crane-tip radius 5 m + closing) outside the stems' bounding box
    assert min(lons) > min(p.lon for p in stems) - 10 / geohelp.m_per_deg_lon(60.9)
    assert max(lats) < max(p.lat for p in stems) + 10 / geohelp.M_PER_DEG_LAT


def test_machine_fallback_uses_the_larger_radius() -> None:
    """Same stems, once as crane tip (r=5) and once as machine (r=10): bigger area."""
    from stanford2010 import parse_hpr
    from test_sabotage_gates import _strip_coordinates

    machine_only = parse_hpr(_strip_coordinates(XT.read_bytes(), only_crane=True), "m.hpr")
    tip_ha = build_area(load_positions([XT]), gap=0.0).area_ha
    mach_pos = StemPositions(
        [
            StemPoint(s.key, s.position.lon, s.position.lat, s.position.source, "m.hpr")
            for s in machine_only.stems
            if s.position
        ],
        len(machine_only.stems),
        0,
        ["m.hpr"],
    )
    assert {p.source for p in mach_pos.points} == {"machine"}
    mach_ha = build_area(mach_pos, gap=0.0).area_ha
    assert mach_ha > 1.5 * tip_ha


# --- honesty -------------------------------------------------------------------------------
def test_no_positions_is_an_error_not_an_empty_area() -> None:
    with pytest.raises(StanfordAreaError, match="no stem has a position"):
        build_area(StemPositions([], 5, 5, ["t.hpr"]))


def test_without_coordinate_is_counted_and_not_in_the_area() -> None:
    p = pts([at(0, 0)])
    p.total, p.without_coordinate = 4, 3
    res = build_area(p, tip_radius=5.0)
    props = res.properties
    assert (props["stems_total"], props["stems_used"], props["stems_without_coordinate"]) == (
        4,
        1,
        3,
    )


@pytest.mark.parametrize("bad", [["--tip-radius", "0"], ["--reach-radius", "-1"], ["--gap", "-2"]])
def test_bad_parameters_are_rejected(
    bad: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["area", str(XT), "--out", str(tmp_path / "o"), *bad]) == 2
    assert "sfr: error:" in capsys.readouterr().err
    assert not (tmp_path / "o").exists()


def test_unreadable_file_writes_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bad = tmp_path / "bad.hpr"
    bad.write_text("<not-xml")
    assert main(["area", str(XT), str(bad), "--out", str(tmp_path / "o")]) == 2
    assert "bad.hpr" in capsys.readouterr().err
    assert not (tmp_path / "o").exists(), "an area from the readable part would be too small"


def test_cli_prints_assumptions(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["area", str(XT), "--out", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "ha in 4 part(s)" in out and "crane tip 5 m, computed tip 10 m, machine 10 m" in out
    assert "0 without coordinate" in out


# --- exactly 6 decimals in the text (EU check R20 reads "11.22899" as 5 decimals) ---------------
_PAIR = re.compile(r"\[(-?[0-9.eE+-]+),(-?[0-9.eE+-]+)\]")


def test_coordinates_are_written_with_exactly_six_decimals(tmp_path: Path) -> None:
    assert main(["area", str(XT), "--out", str(tmp_path)]) == 0
    text = (tmp_path / "area.geojson").read_text()
    tokens = [t for pair in _PAIR.findall(text) for t in pair]
    assert len(tokens) > 100
    # precondition: the data really contains values whose last decimal is 0 (they are what
    # json.dumps would shorten); without such a case this check could not fail
    assert any(t.endswith("0") for t in tokens)
    bad = [t for t in tokens if not re.fullmatch(r"-?\d+\.\d{6}", t)]
    assert bad == []
    # still valid JSON, and the values did not change
    assert json.loads(text) == json.loads(json.dumps(build_area(load_positions([XT])).geojson))


def test_trailing_zero_case_is_constructed() -> None:
    from stanford2010.area import dumps_geojson

    doc = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"area_ha": 1.0},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [
                        [[11.22899, 60.9], [11.3, 60.909289], [11.3, 61.0], [11.22899, 60.9]]
                    ],
                },
            }
        ],
    }
    out = dumps_geojson(doc)
    assert "[11.228990,60.900000]" in out and "[11.300000,60.909289]" in out
    assert json.loads(out) == doc  # same numbers
    assert '"area_ha":1.0' in out  # properties untouched


# --- ProducerCountry -----------------------------------------------------------------------
def test_producer_country_is_set_only_when_given(tmp_path: Path) -> None:
    assert main(["area", str(XT), "--out", str(tmp_path / "a")]) == 0
    props = json.loads((tmp_path / "a" / "area.geojson").read_text())["features"][0]["properties"]
    assert "ProducerCountry" not in props
    assert main(["area", str(XT), "--out", str(tmp_path / "b"), "--producer-country", "NO"]) == 0
    props = json.loads((tmp_path / "b" / "area.geojson").read_text())["features"][0]["properties"]
    assert props["ProducerCountry"] == "NO"


@pytest.mark.parametrize("bad", ["no", "EL", "UK", "XX", "N", "NOR", ""])
def test_invalid_producer_country_is_exit_2_and_writes_nothing(
    bad: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "o"
    assert main(["area", str(XT), "--out", str(out), "--producer-country", bad]) == 2
    assert "ISO 3166-1 alpha-2" in capsys.readouterr().err
    assert not out.exists()
