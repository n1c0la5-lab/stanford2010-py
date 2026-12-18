"""``sfr verify --crs``: the same declared area in Stereo 70 gives the same result."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("shapely")
pytest.importorskip("pyproj")

import pyproj

import geohelp
from stanford2010 import StanfordAreaError
from stanford2010.area import StemPoint, StemPositions
from stanford2010.cli import main
from stanford2010.verify import verify_positions

LON0, LAT0 = 25.0, 46.0  # Romania, constructed


def positions() -> StemPositions:
    offsets = [(0, 0), (40, 40), (53, 0), (90, 0)]  # inside, inside, edge, outside
    pts = [geohelp.offset(LON0, LAT0, e, n) for e, n in offsets]
    stems = [StemPoint(str(i), lon, lat, "crane_tip", "t") for i, (lon, lat) in enumerate(pts)]
    return StemPositions(stems, len(stems), 0, ["t"])


def square() -> dict[str, Any]:
    w, s = geohelp.offset(LON0, LAT0, -50, -50)
    e, n = geohelp.offset(LON0, LAT0, 50, 50)
    return geohelp.rectangle(w, s, e, n)


def in_crs(geometry: dict[str, Any], epsg: int) -> dict[str, Any]:
    t = pyproj.Transformer.from_crs(4326, epsg, always_xy=True)
    ring = [list(t.transform(x, y)) for x, y in geometry["coordinates"][0]]
    return {"type": "Polygon", "coordinates": [ring]}


def run(geometry: dict[str, Any], crs: str | None = None) -> dict[str, Any]:
    return verify_positions(positions(), [("declared", geometry)], crs=crs)


def test_stereo70_gives_the_same_result_as_wgs84() -> None:
    wgs, stereo = run(square()), run(in_crs(square(), 3844), "EPSG:3844")
    assert (wgs["inside"], wgs["edge"], wgs["outside"]) == (2, 1, 1)
    for a, b in zip(wgs["checks"], stereo["checks"], strict=True):
        assert a.status == b.status and a.distance_m == pytest.approx(b.distance_m, abs=0.05)
    assert (wgs["declared_crs"], stereo["declared_crs"]) == ("WGS84", "EPSG:3844")


def test_easting_comes_first() -> None:
    """Known point: the Stereo 70 origin (25 E, 46 N) is at easting and northing 500 km."""
    e, n = in_crs(square(), 3844)["coordinates"][0][0]
    assert 499_000 < e < 501_000 and 499_000 < n < 501_000


def test_wrong_system_moves_the_area() -> None:
    res = run(in_crs(square(), 3844), "EPSG:32635")
    assert res["outside"] == 4 and res["max_distance_m"] > 100_000


def test_projected_coordinates_without_crs_are_an_error() -> None:
    with pytest.raises(StanfordAreaError, match="--crs"):
        run(in_crs(square(), 3844))


@pytest.mark.parametrize("crs", ["EPSG:999999", "nonsense", "EPSG:5703"])
def test_unusable_systems_are_an_error(crs: str) -> None:
    with pytest.raises(StanfordAreaError):
        run(square(), crs)


def test_command_line(tmp_path: Path, data_dir: Path) -> None:
    stems = data_dir / "HPR_V0303_MaxiXT_0116_20240424.hpr"
    example = Path(__file__).parent.parent / "examples/HPR_V0303_MaxiXT_0116_declared_area.geojson"
    geometry = json.loads(example.read_text())["features"][0]["geometry"]
    declared = tmp_path / "utm.geojson"
    declared.write_text(json.dumps(in_crs(geometry, 25832)))
    args = ["verify", str(stems), "--area", str(declared), "--out", str(tmp_path)]
    assert main(args) == 2
    assert main([*args, "--crs", "EPSG:25832"]) == 1
    doc = json.loads((tmp_path / "verify.json").read_text())
    assert (doc["inside"], doc["edge"], doc["outside"]) == (55, 1, 3)
