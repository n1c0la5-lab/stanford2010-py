"""Stage 2: ``sfr verify``. Declared areas are drawn by the test in plain Python."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("shapely")
pytest.importorskip("pyproj")

import geohelp
from conftest import DATA
from stanford2010 import StanfordAreaError, read_hpr
from stanford2010.area import StemPoint, StemPositions, load_positions
from stanford2010.cli import main
from stanford2010.verify import load_declared, verify_positions

XT = DATA / "HPR_V0303_MaxiXT_0116_20240424.hpr"
LON0, LAT0 = 11.2, 60.9


def at(east: float, north: float) -> tuple[float, float]:
    return geohelp.offset(LON0, LAT0, east, north)


def square(half: float = 50.0, east: float = 0.0, north: float = 0.0) -> dict[str, Any]:
    """Square of side 2*half metres, centre ``east``/``north`` metres from (LON0, LAT0)."""
    w, s = at(east - half, north - half)
    e, n = at(east + half, north + half)
    return geohelp.rectangle(w, s, e, n)


def pos(coords: list[tuple[float, float]], source: str = "crane_tip") -> StemPositions:
    points = [StemPoint(f"s{i}", lon, lat, source, "t.hpr") for i, (lon, lat) in enumerate(coords)]
    return StemPositions(points, len(points), 0, ["t.hpr"])


def run(positions: StemPositions, *areas: dict[str, Any], **kw: Any) -> dict[str, Any]:
    return verify_positions(positions, [("test", a) for a in areas], **kw)


def stem_bbox(file: Path) -> tuple[float, float, float, float]:
    p = [s.position for s in read_hpr(file).stems if s.position]
    return (
        min(q.lon for q in p), min(q.lat for q in p),
        max(q.lon for q in p), max(q.lat for q in p),
    )  # fmt: skip


def write_geojson(path: Path, geometry: dict[str, Any]) -> Path:
    path.write_text(json.dumps({"type": "Feature", "properties": {}, "geometry": geometry}))
    return path


# --- inside / outside / distance -----------------------------------------------------------
def test_stems_in_the_area_are_inside() -> None:
    res = run(pos([at(0, 0), at(30, -20), at(-45, 45)]), square(50))
    assert (res["inside"], res["edge"], res["outside"]) == (3, 0, 0)
    assert res["passed"] is True and res["max_distance_m"] == 0.0


def test_distance_to_the_nearest_boundary_in_metres() -> None:
    # square covers east/north -50..50; stems 60 m, 100 m east -> 10 m and 50 m outside
    res = run(pos([at(60, 0), at(100, 0), at(0, 0)]), square(50), tolerance=0.0)
    d = {c.key: c.distance_m for c in res["checks"]}
    assert d["s0"] == pytest.approx(10.0, abs=0.2)
    assert d["s1"] == pytest.approx(50.0, abs=0.2)
    assert d["s2"] == 0.0
    assert (res["inside"], res["outside"]) == (1, 2)


def test_edge_is_outside_but_within_tolerance_of_the_source() -> None:
    # crane tip: tolerance 5 m. 3 m outside -> edge, 7 m outside -> outside
    res = run(pos([at(53, 0), at(57, 0)], "crane_tip"), square(50))
    assert [c.status for c in res["checks"]] == ["edge", "outside"]
    assert res["passed"] is False


def test_machine_position_uses_the_larger_default_tolerance() -> None:
    # machine: tolerance 10 m. 7 m outside is an edge case here, 12 m is outside
    res = run(pos([at(57, 0), at(62, 0)], "machine"), square(50))
    assert [c.status for c in res["checks"]] == ["edge", "outside"]


def test_explicit_tolerance_overrides_the_source_radius() -> None:
    res = run(pos([at(57, 0)], "crane_tip"), square(50), tolerance=8.0)
    assert res["checks"][0].status == "edge" and res["checks"][0].tolerance_m == 8.0


def test_multiple_declared_polygons_are_united() -> None:
    res = run(pos([at(0, 0), at(300, 0)]), square(50), square(50, east=300))
    assert res["inside"] == 2 and res["declared_polygons"] == 2


def test_stems_without_coordinate_are_counted_never_inside() -> None:
    p = pos([at(0, 0)])
    p.total, p.without_coordinate = 4, 3
    res = run(p, square(50))
    assert res["stems_total"] == 4 and res["stems_with_coordinate"] == 1
    assert res["stems_without_coordinate"] == 3 and res["inside"] == 1


def test_all_stems_without_coordinate_is_an_error() -> None:
    with pytest.raises(StanfordAreaError, match="nothing to compare"):
        run(StemPositions([], 3, 3, ["t.hpr"]), square(50))


# --- real file: drawn area around, shifted area, edge -------------------------------------
def _bbox_polygon(file: Path, margin_m: float, shift_north_m: float = 0.0) -> dict[str, Any]:
    w, s, e, n = stem_bbox(file)
    lat = (s + n) / 2
    dlon = margin_m / geohelp.m_per_deg_lon(lat)
    dlat = margin_m / geohelp.M_PER_DEG_LAT
    shift = shift_north_m / geohelp.M_PER_DEG_LAT
    return geohelp.rectangle(w - dlon, s - dlat + shift, e + dlon, n + dlat + shift)


def test_real_stems_inside_a_polygon_drawn_around_them() -> None:
    res = run(load_positions([XT]), _bbox_polygon(XT, margin_m=1.0))
    assert res["stems_with_coordinate"] == 59
    assert (res["inside"], res["edge"], res["outside"]) == (59, 0, 0)


def test_same_polygon_shifted_100_m_puts_every_stem_outside() -> None:
    _w, s, _e, n = stem_bbox(XT)
    height_m = (n - s) * geohelp.M_PER_DEG_LAT
    # shift so that the shifted polygon's southern edge is 100 m north of the northernmost stem
    res = run(load_positions([XT]), _bbox_polygon(XT, 0.0, shift_north_m=height_m + 100.0))
    assert (res["inside"], res["edge"], res["outside"]) == (0, 0, 59)
    dists = sorted(c.distance_m for c in res["checks"])
    assert dists[0] == pytest.approx(100.0, abs=1.0)
    assert dists[-1] == pytest.approx(100.0 + height_m, abs=1.0)
    assert res["max_distance_m"] == dists[-1]


def test_stems_just_outside_are_edge_not_findings() -> None:
    _w, s, e, n = stem_bbox(XT)
    lat = (s + n) / 2
    clip = e - 3.0 / geohelp.m_per_deg_lon(lat)  # east edge 3 m inside the easternmost stem
    poly = _bbox_polygon(XT, margin_m=1.0)
    poly["coordinates"][0] = [[min(x, clip) if x > e else x, y] for x, y in poly["coordinates"][0]]
    expected = sum(1 for q in read_hpr(XT).stems if q.position and q.position.lon > clip)
    assert expected >= 1  # precondition: the construction really leaves a stem outside
    res = run(load_positions([XT]), poly)
    assert (res["edge"], res["outside"]) == (expected, 0), "stems <= 3 m out (< 5 m): edge"
    assert res["passed"] is True
    assert 0 < res["max_distance_m"] <= 3.2


# --- CLI, files, exit codes -----------------------------------------------------------------
def test_cli_inside_exit_0_and_files(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    area = write_geojson(tmp_path / "a.geojson", _bbox_polygon(XT, 1.0))
    out = tmp_path / "o"
    assert main(["verify", str(XT), "--area", str(area), "--out", str(out)]) == 0
    text = capsys.readouterr().out
    assert "inside: 59   edge: 0   outside: 0" in text and "PASSED" in text
    doc = json.loads((out / "verify.json").read_text())
    assert doc["inside"] == 59 and doc["passed"] is True and doc["findings"] == []
    gj = json.loads((out / "verify.geojson").read_text())
    assert gj["type"] == "FeatureCollection" and gj["features"] == []


def test_cli_exit_code_1_when_stems_are_outside(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    area = write_geojson(tmp_path / "a.geojson", _bbox_polygon(XT, 0.0, shift_north_m=300.0))
    out = tmp_path / "o"
    assert main(["verify", str(XT), "--area", str(area), "--out", str(out)]) == 1
    assert "STEMS OUTSIDE THE DECLARED AREA" in capsys.readouterr().out
    doc = json.loads((out / "verify.json").read_text())
    assert doc["outside"] == 59 and doc["passed"] is False and len(doc["findings"]) == 59
    gj = json.loads((out / "verify.geojson").read_text())
    assert len(gj["features"]) == 59
    f = gj["features"][0]
    assert f["geometry"]["type"] == "Point" and 10 < f["geometry"]["coordinates"][0] < 12  # lon
    assert f["properties"]["status"] == "outside" and f["properties"]["distance_m"] > 0


def test_cli_accepts_featurecollection_and_bare_multipolygon(tmp_path: Path) -> None:
    g = _bbox_polygon(XT, 1.0)
    fc = tmp_path / "fc.geojson"
    fc.write_text(
        json.dumps({"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": g}]})
    )
    mp = write_geojson(
        tmp_path / "mp.geojson", {"type": "MultiPolygon", "coordinates": [g["coordinates"]]}
    )
    bare = tmp_path / "bare.geojson"
    bare.write_text(json.dumps(g))
    for a in (fc, mp, bare):
        assert main(["verify", str(XT), "--area", str(a), "--out", str(tmp_path / a.stem)]) == 0


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("{not json", "not valid JSON"),
        (json.dumps({"type": "Point", "coordinates": [11.2, 60.9]}), "unsupported GeoJSON type"),
        (
            json.dumps({"type": "FeatureCollection", "features": []}),
            "contains no polygon",
        ),
        (
            # bow tie: self-intersecting ring
            json.dumps(
                {
                    "type": "Polygon",
                    "coordinates": [
                        [[11.2, 60.9], [11.3, 61.0], [11.3, 60.9], [11.2, 61.0], [11.2, 60.9]]
                    ],
                }
            ),
            "not a valid polygon",
        ),
    ],
)
def test_bad_declared_area_is_a_clear_error_exit_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], content: str, message: str
) -> None:
    a = tmp_path / "a.geojson"
    a.write_text(content)
    assert main(["verify", str(XT), "--area", str(a), "--out", str(tmp_path / "o")]) == 2
    err = capsys.readouterr().err
    assert err.startswith("sfr: error:") and "a.geojson" in err
    assert not (tmp_path / "o").exists()


def test_declared_area_with_swapped_axes_is_rejected_by_range() -> None:
    # Sydney written as [lat, lon] = [-33.9, 151.2]: "latitude" 151.2 is impossible
    ring = [[-33.9, 151.2], [-33.9, 151.3], [-33.8, 151.3], [-33.9, 151.2]]
    with pytest.raises(StanfordAreaError, match=r"not \[longitude, latitude\]"):
        run(pos([at(0, 0)]), {"type": "Polygon", "coordinates": [ring]})


def test_missing_area_file_is_clear(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rc = main(["verify", str(XT), "--area", str(tmp_path / "nope.geojson"), "--out", str(tmp_path)])
    assert rc == 2 and "cannot read file" in capsys.readouterr().err


def test_load_declared_reads_feature_collections(tmp_path: Path) -> None:
    g = _bbox_polygon(XT, 1.0)
    p = tmp_path / "f.geojson"
    p.write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "features": [
                    {"type": "Feature", "geometry": g},
                    {"type": "Feature", "geometry": g},
                ],
            }
        )
    )
    assert len(load_declared(p)) == 2


def test_cli_reports_unchecked_stems(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from test_sabotage_gates import _strip_coordinates

    raw = XT.read_bytes()
    # remove the coordinates of the first 5 stems only (crane tip and machine position)
    head, sep, tail = raw.decode("utf-8-sig").partition("</Stem>")
    assert sep
    stripped = _strip_coordinates(head.encode()) + sep.encode() + tail.encode()
    f = tmp_path / "partial.hpr"
    f.write_bytes(stripped)
    area = write_geojson(tmp_path / "a.geojson", _bbox_polygon(XT, 1.0))
    rc = main(["verify", str(f), "--area", str(area), "--out", str(tmp_path / "o")])
    out = capsys.readouterr().out
    assert rc == 0
    assert "inside: 58" in out and "1 stem(s) without coordinate" in out
