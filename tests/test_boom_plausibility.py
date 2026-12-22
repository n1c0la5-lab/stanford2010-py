"""Gate: plausibility rules for boom values (Skogforsk, communication December 2026).

The synthetic files are derived from ``HPR_V0303_MaxiXT_0116`` with its reported crane tips
removed, so that every stem with boom data would get a computed tip if the data is accepted.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

import pytest

from conftest import DATA
from stanford2010 import read_hpr
from stanford2010.crane import MAX_ZERO_ANGLE_SHARE, MIN_EXTENSION_SPREAD_M, check_boom
from stanford2010.reader import parse_hpr
from stanford2010.summary import format_table, summarize

XT = DATA / "HPR_V0303_MaxiXT_0116_20240424.hpr"
TIP_BLOCK = re.compile(
    rb'<StemCoordinates receiverPosition="Crane tip position when felling the tree".*?'
    rb"</StemCoordinates>",
    re.S,
)
BOOM_BLOCK = re.compile(
    rb'\s*<BoomPositioning boomPositioningCategory="Felling">.*?</BoomPositioning>', re.S
)
ANGLE = re.compile(rb"<BoomAngle>\d+</BoomAngle>")
EXTENSION = re.compile(rb"<BoomExtension>\d+</BoomExtension>")


def without_tips() -> bytes:
    data, n = TIP_BLOCK.subn(b"", XT.read_bytes())
    assert n == 59
    return data


def replace_first(
    pattern: re.Pattern[bytes], data: bytes, count: int, make: Callable[[int], bytes]
) -> bytes:
    """Replace the first ``count`` matches; ``make(i)`` gives the i-th replacement."""
    state = {"i": 0}

    def repl(m: re.Match[bytes]) -> bytes:
        i = state["i"]
        state["i"] += 1
        return make(i) if i < count else m.group(0)

    out = pattern.sub(repl, data)
    assert state["i"] >= count
    return out


def zero_angles(data: bytes, count: int) -> bytes:
    # the first stems of the file have no zero angle (checked in test_base_file_is_clean)
    return replace_first(ANGLE, data, count, lambda _: b"<BoomAngle>0</BoomAngle>")


def with_booms(n: int) -> bytes:
    """Keep the boom data of the first ``n`` stems that have it, drop it from the others."""
    state = {"i": 0}

    def repl(m: re.Match[bytes]) -> bytes:
        state["i"] += 1
        return m.group(0) if state["i"] <= n else b""

    out = BOOM_BLOCK.sub(repl, without_tips())
    assert state["i"] == 58
    return out


def quality(data: bytes) -> dict[str, Any]:
    q: dict[str, Any] = summarize(parse_hpr(data))["position_quality"]
    return q


def sources(data: bytes) -> dict[str, int]:
    s: dict[str, int] = summarize(parse_hpr(data))["stems"]["coordinate_source"]
    return s


def test_base_file_is_clean() -> None:
    """The base of the synthetic files passes every rule; otherwise the tests prove nothing."""
    data = without_tips()
    assert sources(data) == {"crane_tip_computed": 58, "machine": 1}
    q = quality(data)
    assert q["boom_angle_zero_share"] == 0
    assert q["boom_data_reasons"] == [] and q["boom_data_warnings"] == []
    first_angles = ANGLE.findall(data)[:3]
    assert b"<BoomAngle>0</BoomAngle>" not in first_angles


def test_threshold_is_a_named_five_percent() -> None:
    assert MAX_ZERO_ANGLE_SHARE * 100 == 5


def test_more_than_five_percent_zero_angles_discard_the_file() -> None:
    data = zero_angles(without_tips(), 4)  # 4 of 58 = 6.9 %
    assert sources(data) == {"machine": 59}
    q = quality(data)
    assert q["boom_data_usable"] is False
    assert q["boom_angle_zero_share"] == pytest.approx(4 / 58, abs=1e-4)
    assert "BoomAngle discarded: 6.9 % zero values (threshold 5 %)" in q["boom_data_reasons"]
    assert "BoomAngle discarded: 6.9 % zero values (threshold 5 %)" in q["boom_data_note"]


@pytest.mark.parametrize(
    ("zeros", "usable"),
    [(1, True), (2, True), (3, False)],
    ids=["2.5%", "exactly 5%", "7.5%"],
)
def test_exactly_at_the_threshold(zeros: int, usable: bool) -> None:
    data = zero_angles(with_booms(40), zeros)
    q = quality(data)
    assert q["stems_with_boom_data"] == 40
    assert q["boom_angle_zero_share"] == pytest.approx(zeros / 40)
    assert q["boom_data_usable"] is usable
    if usable:
        assert sources(data) == {"crane_tip_computed": 40, "machine": 19}
        assert q["boom_data_reasons"] == []
    else:
        assert sources(data) == {"machine": 59}
        assert q["boom_data_reasons"] == ["BoomAngle discarded: 7.5 % zero values (threshold 5 %)"]


def test_extension_1000_for_every_stem_is_discarded() -> None:
    data = EXTENSION.sub(b"<BoomExtension>1000</BoomExtension>", without_tips())
    assert sources(data) == {"machine": 59}
    q = quality(data)
    assert q["boom_data_usable"] is False
    assert q["boom_extension_spread_m"] == 0
    assert "boom extension never changes in this file (default value?)" in q["boom_data_reasons"]


def test_both_rules_are_reported_together() -> None:
    data = zero_angles(EXTENSION.sub(b"<BoomExtension>1000</BoomExtension>", without_tips()), 10)
    reasons = quality(data)["boom_data_reasons"]
    assert len(reasons) == 2 and reasons[0].startswith("BoomAngle discarded: 17.2 %")


def test_very_small_spread_warns_but_still_computes() -> None:
    # 1000 cm and 1010 cm alternating: standard deviation 0.05 m
    data = replace_first(
        EXTENSION,
        without_tips(),
        58,
        lambda i: b"<BoomExtension>%d</BoomExtension>" % (1000 + 10 * (i % 2)),
    )
    q = quality(data)
    assert sources(data) == {"crane_tip_computed": 58, "machine": 1}
    assert q["boom_extension_spread_m"] == pytest.approx(0.05)
    assert q["boom_data_warnings"] == [
        "BoomExtension varies very little: standard deviation 0.05 m "
        "(warning below 1 m; placeholder value?)"
    ]
    assert "boom data warning: BoomExtension varies very little" in format_table(
        summarize(parse_hpr(data))
    )


def test_measured_spread_of_the_test_file_does_not_warn() -> None:
    """The threshold is below the spread of the only test file with measured extensions."""
    check = check_boom(read_hpr(XT).stems)
    assert check.extension_spread_m == pytest.approx(1.0978, abs=1e-4)
    assert check.extension_spread_m is not None
    assert check.extension_spread_m > MIN_EXTENSION_SPREAD_M
    assert check.warnings == []


def test_no_file_of_the_seven_warns_about_spread() -> None:
    """Measurement behind the threshold: spreads are either 0 (constant) or >= 1.10 m."""
    spreads = {}
    for path in sorted(DATA.glob("HPR_*.hpr")):
        check = check_boom(read_hpr(path).stems)
        spreads[path.name[:34]] = check.extension_spread_m
        assert check.warnings == []
    measured = [v for v in spreads.values() if v]
    assert min(measured) == pytest.approx(1.0978, abs=1e-4)
    assert sorted(v for v in spreads.values() if v == 0) == [0, 0, 0]


def test_extension_unit_is_reported_as_assumption() -> None:
    q = quality(XT.read_bytes())
    assert q["boom_extension_unit"]["value"] == "cm"
    assert q["boom_extension_unit"]["assumed"] is True
    assert "boom extension read in cm (assumption:" in format_table(summarize(read_hpr(XT)))
