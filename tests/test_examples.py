"""The files in examples/ are what the commands produce today (no silent drift)."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

pytest.importorskip("shapely")
pytest.importorskip("pyproj")

from conftest import DATA
from stanford2010.cli import main

EX = Path(__file__).parent.parent / "examples"
XT = DATA / "HPR_V0303_MaxiXT_0116_20240424.hpr"
STEM = "HPR_V0303_MaxiXT_0116"


def _load(p: Path) -> object:
    return json.loads(p.read_text())


def _same(a: object, b: object) -> bool:
    """Equal, except that floats may differ in the last output digit (PROJ/GEOS versions)."""
    if isinstance(a, float) and isinstance(b, float):
        return math.isclose(a, b, rel_tol=1e-3, abs_tol=3e-6)
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b, strict=True))
    return a == b


def test_example_area_is_reproducible(tmp_path: Path) -> None:
    assert main(["area", str(XT), "--out", str(tmp_path), "--producer-country", "NO"]) == 0
    assert _same(_load(tmp_path / "area.geojson"), _load(EX / f"{STEM}_area.geojson"))


def test_example_verify_is_reproducible(tmp_path: Path) -> None:
    declared = EX / f"{STEM}_declared_area.geojson"
    assert main(["verify", str(XT), "--area", str(declared), "--out", str(tmp_path)]) == 1
    assert _same(_load(tmp_path / "verify.json"), _load(EX / f"{STEM}_verify.json"))
    assert _same(_load(tmp_path / "verify.geojson"), _load(EX / f"{STEM}_verify.geojson"))


def test_example_verify_shows_inside_edge_and_outside() -> None:
    doc = _load(EX / f"{STEM}_verify.json")
    assert isinstance(doc, dict)
    assert (doc["inside"], doc["edge"], doc["outside"]) == (55, 1, 3)


def test_declared_area_is_labelled_as_constructed() -> None:
    doc = _load(EX / f"{STEM}_declared_area.geojson")
    assert isinstance(doc, dict)
    assert "NOT a real parcel" in doc["features"][0]["properties"]["name"]
