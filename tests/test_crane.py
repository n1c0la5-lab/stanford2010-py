"""Computed crane tips: formula, refusal of default values, position quality."""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

import pytest

import geohelp
from conftest import DATA
from stanford2010 import BoomPosition, Coordinate, read_hpr
from stanford2010.crane import crane_tip
from stanford2010.reader import parse_hpr
from stanford2010.summary import summarize

XT = DATA / "HPR_V0303_MaxiXT_0116_20240424.hpr"
DEERE_MM = DATA / "HPR_V0302_TimberMaticH_020513_20240117.hpr"
TIP_BLOCK = re.compile(
    rb'<StemCoordinates receiverPosition="Crane tip position when felling the tree".*?'
    rb"</StemCoordinates>",
    re.S,
)


def distance(a: Coordinate, b: Coordinate) -> float:
    return math.hypot(
        (a.lon - b.lon) * geohelp.m_per_deg_lon(a.lat), (a.lat - b.lat) * geohelp.M_PER_DEG_LAT
    )


def without_tips() -> bytes:
    data, n = TIP_BLOCK.subn(b"", XT.read_bytes())
    assert n == 59
    return data


def percentile95(values: list[float]) -> float:
    return sorted(values)[math.ceil(0.95 * len(values)) - 1]


@pytest.mark.parametrize(
    ("bearing", "angle", "east", "north"),
    [(0, 0, 0, 10), (0, 90, 10, 0), (90, 90, 0, -10), (270, 0, -10, 0), (200, 250, 10, 0)],
)
def test_direction_and_length(bearing: float, angle: float, east: float, north: float) -> None:
    start = Coordinate(60.0, 11.0, 200.0, "machine")
    tip = crane_tip(start, BoomPosition(angle, 10.0, bearing))
    lon, lat = geohelp.offset(11.0, 60.0, east, north)
    assert distance(tip, Coordinate(lat, lon, None, "x")) < 0.06  # geohelp itself: 0.5 % of 10 m
    assert tip.source == "crane_tip_computed"


def test_length_against_proj() -> None:
    pyproj = pytest.importorskip("pyproj")
    tip = crane_tip(Coordinate(60.0, 11.0, None, "machine"), BoomPosition(33, 10.0, 100))
    azimuth, _, metres = pyproj.Geod(ellps="WGS84").inv(11.0, 60.0, tip.lon, tip.lat)
    assert metres == pytest.approx(10.0, abs=0.002)
    assert azimuth == pytest.approx(133, abs=0.02)


def test_computed_tips_agree_with_reported_tips() -> None:
    """Checks the formula only: the machine probably derives its tip from the same sensors."""
    reported = {s.key: s.coordinates["crane_tip"] for s in read_hpr(XT).stems}
    stems = parse_hpr(without_tips()).stems
    errors = [
        distance(reported[s.key], s.coordinates["crane_tip_computed"])
        for s in stems
        if "crane_tip_computed" in s.coordinates
    ]
    assert len(errors) == 58  # one of the 59 stems has no boom data
    assert sorted(errors)[29] == pytest.approx(0.77, abs=0.03)
    assert percentile95(errors) == pytest.approx(0.98, abs=0.03)
    assert summarize(parse_hpr(without_tips()))["stems"]["coordinate_source"] == {
        "crane_tip_computed": 58,
        "machine": 1,
    }


@pytest.mark.parametrize("wrong", ["angle sign", "angle only", "bearing only", "millimetres"])
def test_a_wrong_formula_would_be_noticed(wrong: str) -> None:
    errors = []
    for s in read_hpr(XT).stems:
        if s.boom is None:
            continue
        b = s.boom
        used = {
            "angle sign": BoomPosition(-b.angle_deg, b.extension_m, b.machine_bearing_deg),
            "angle only": BoomPosition(b.angle_deg, b.extension_m, 0),
            "bearing only": BoomPosition(0, b.extension_m, b.machine_bearing_deg),
            "millimetres": BoomPosition(b.angle_deg, b.extension_m / 10, b.machine_bearing_deg),
        }[wrong]
        tip = crane_tip(s.coordinates["machine"], used)
        errors.append(distance(tip, s.coordinates["crane_tip"]))
    assert percentile95(errors) > 3.0


def test_a_reported_tip_is_never_replaced() -> None:
    assert all("crane_tip_computed" not in s.coordinates for s in read_hpr(XT).stems)


@pytest.mark.parametrize(
    ("pattern", "value", "reason"),
    [
        (rb"<BoomExtension>\d+<", b"<BoomExtension>1000<", "boom extension never changes"),
        (rb"<MachineBearing>\d+<", b"<MachineBearing>0<", "machine bearing never changes"),
    ],
)
def test_constant_values_are_not_measurements(pattern: bytes, value: bytes, reason: str) -> None:
    report = parse_hpr(re.sub(pattern, value, without_tips()))
    summary = summarize(report)
    assert summary["stems"]["coordinate_source"] == {"machine": 59}
    assert reason in summary["position_quality"]["boom_data_note"]


def test_one_implausible_extension_stops_the_whole_file() -> None:
    data = without_tips().replace(b"<BoomExtension>571<", b"<BoomExtension>5710<", 1)
    assert data != without_tips()
    summary = summarize(parse_hpr(data))
    assert summary["stems"]["coordinate_source"] == {"machine": 59}
    assert "not in centimetres" in summary["position_quality"]["boom_data_note"]


def test_only_the_boom_position_at_felling_counts() -> None:
    data = without_tips().replace(b'Category="Felling"', b'Category="Last log cut"')
    assert all(s.boom is None for s in parse_hpr(data).stems)


@pytest.mark.parametrize(
    ("name", "rating", "note"),
    [
        ("HPR_V0201_MaxiXplorer_0310_20170309", "crane_tip", "no complete boom data"),
        ("HPR_V0300_TimberMaticH_020125_20210211", "limited", "no complete boom data"),
        ("HPR_V0302_TimberMaticH_020513_20240117", "limited", "not in centimetres"),
        ("HPR_V0303_MaxiXplorer_031900_20200320_MTPS", "limited", "extension never changes"),
        ("HPR_V0303_MaxiXplorer_0324_20220424", "limited", "extension never changes"),
        ("HPR_V0303_MaxiXT_0116_20240424", "crane_tip", None),
        ("HPR_V0306_TimberMaticH_021015_20241119", "limited", "extension never changes"),
    ],
)
def test_quality_of_every_test_file(name: str, rating: str, note: str | None) -> None:
    quality: dict[str, Any] = summarize(read_hpr(DATA / f"{name}.hpr"))["position_quality"]
    assert quality["rating"] == rating
    assert quality["boom_data_note"] is None if note is None else note in quality["boom_data_note"]
    assert quality["share_by_source"] and sum(quality["share_by_source"].values()) == 1


def test_quality_with_missing_positions() -> None:
    every = re.compile(rb"<StemCoordinates.*?</StemCoordinates>", re.S)
    one_stem = XT.read_bytes().split(b"</Stem>", 1)
    one_missing = every.sub(b"", one_stem[0]) + b"</Stem>" + one_stem[1]
    assert summarize(parse_hpr(one_missing))["position_quality"]["rating"] == "incomplete"
    none = every.sub(b"", XT.read_bytes())
    assert summarize(parse_hpr(none))["position_quality"]["rating"] == "none"


def test_deere_file_really_exceeds_centimetres() -> None:
    values = [int(v) for v in re.findall(rb"<BoomExtension>(\d+)<", DEERE_MM.read_bytes())]
    assert (min(values), max(values)) == (2342, 10134)


def test_computed_radius_is_used(tmp_path: Path) -> None:
    pytest.importorskip("shapely")
    pytest.importorskip("pyproj")
    from stanford2010.area import StemPoint, StemPositions, build_area

    p = StemPositions([StemPoint("a", 11.0, 60.0, "crane_tip_computed", "t")], 1, 0, ["t"])
    assert build_area(p).area_ha == pytest.approx(math.pi * 100 / 1e4, rel=0.01)
    assert build_area(p, computed_radius=3).area_ha == pytest.approx(math.pi * 9 / 1e4, rel=0.01)
