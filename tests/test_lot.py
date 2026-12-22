"""Gate: lot.json of every test file is valid against schemas/lot.schema.json and its volumes
are those of summary.json.

`jsonschema` is imported at module level on purpose: if it is missing, the run fails instead
of skipping these tests.
"""

from __future__ import annotations

import copy
import gzip
import hashlib
import json
import math
from pathlib import Path
from typing import Any

import jsonschema
import pytest

from conftest import DATA
from stanford2010.cli import main

ROOT = Path(__file__).parent.parent
SCHEMA = json.loads((ROOT / "schemas" / "lot.schema.json").read_text())
FILES = sorted(DATA.glob("HPR_*.hpr"))
XT = DATA / "HPR_V0303_MaxiXT_0116_20240424.hpr"


def export(path: Path, out: Path, *extra: str) -> tuple[dict[str, Any], dict[str, Any]]:
    assert main(["export", str(path), "--out", str(out), *extra]) == 0
    lot = json.loads((out / "lot.json").read_text())
    summary = json.loads((out / "summary.json").read_text())
    return lot, summary


def errors(doc: object) -> list[str]:
    validator = jsonschema.Draft202012Validator(SCHEMA)
    return [e.message for e in validator.iter_errors(doc)]


def test_schema_itself_is_valid() -> None:
    jsonschema.Draft202012Validator.check_schema(SCHEMA)


def test_seven_files_are_checked() -> None:
    assert len(FILES) == 7


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name[:24])
def test_lot_json_of_every_test_file(path: Path, tmp_path: Path) -> None:
    lot, summary = export(path, tmp_path)
    assert errors(lot) == []
    # volumes are exactly those of summary.json, category by category
    assert lot["volume_m3"]["logs_by_category"] == summary["logs"]["volume_m3_by_category"]
    assert (
        lot["volume_m3"]["felled_stem_estimates_by_category"]
        == summary["felled_stem_estimates_m3_by_category"]
    )
    assert lot["volume_m3"]["logs_by_category"]  # something was compared
    # per species: stems and every category add up to the file totals (never across categories)
    assert sum(s["stems"] for s in lot["species"]) == summary["stems"]["total"] == lot["stems"]
    for category, total in summary["logs"]["volume_m3_by_category"].items():
        parts = [s["log_volume_m3_by_category"].get(category, 0.0) for s in lot["species"]]
        assert math.fsum(parts) == pytest.approx(total, abs=1e-5)
    assert lot["source"]["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert lot["source"]["file"] == path.name
    assert lot["eudr_reference"] is None and lot["eudr_verification"] is None
    assert lot["area_ha"] is None and lot["area_geojson"] is None
    assert lot["position_quality"] == summary["position_quality"]
    assert lot["anonymized"] is False
    assert len(lot["objects"]) == 1 and lot["objects"][0]["name"]


def test_checksum_is_of_the_stored_file(tmp_path: Path) -> None:
    packed = tmp_path / "xt.hprz"
    packed.write_bytes(gzip.compress(XT.read_bytes()))
    lot, _ = export(packed, tmp_path / "out")
    assert lot["source"]["sha256"] == hashlib.sha256(packed.read_bytes()).hexdigest()
    assert lot["source"]["sha256"] != hashlib.sha256(XT.read_bytes()).hexdigest()


@pytest.mark.parametrize(
    "damage",
    [
        "mixed volume",
        "short checksum",
        "missing eudr field",
        "extra field",
        "unknown rating",
        "negative volume",
    ],
)
def test_schema_rejects_broken_manifests(damage: str, tmp_path: Path) -> None:
    """The schema really checks: each broken copy of a valid manifest is rejected."""
    lot, _ = export(XT, tmp_path)
    bad = copy.deepcopy(lot)
    if damage == "mixed volume":
        bad["volume_m3"]["total_m3"] = 15.0
    elif damage == "short checksum":
        bad["source"]["sha256"] = bad["source"]["sha256"][:40]
    elif damage == "missing eudr field":
        del bad["eudr_verification"]
    elif damage == "extra field":
        bad["operator_name"] = "x"
    elif damage == "unknown rating":
        bad["position_quality"]["rating"] = "excellent"
    else:
        bad["volume_m3"]["logs_by_category"]["m3sob"] = -1.0
    assert errors(lot) == []
    assert errors(bad) != []


def test_lot_json_with_area(tmp_path: Path) -> None:
    pytest.importorskip("shapely")
    pytest.importorskip("pyproj")
    lot, _ = export(XT, tmp_path, "--with-area")
    assert errors(lot) == []
    area = json.loads((tmp_path / lot["area_geojson"]).read_text())
    assert lot["area_ha"] == area["features"][0]["properties"]["area_ha"]
    assert lot["area_ha"] == pytest.approx(0.2701, abs=1e-4)


def test_lot_schema_is_kept_apart_from_the_skogforsk_schemas() -> None:
    assert (ROOT / "schemas" / "lot.schema.json").is_file()
    assert not list((ROOT / "tests" / "schemas").rglob("*.json"))
    assert "not part of StanForD 2010" in SCHEMA["description"]


@pytest.mark.parametrize("name", ["summary", "lot"])
def test_examples_are_what_export_writes(name: str, tmp_path: Path) -> None:
    export(XT, tmp_path)
    example = ROOT / "examples" / f"HPR_V0303_MaxiXT_0116_{name}.json"
    assert json.loads(example.read_text()) == json.loads((tmp_path / f"{name}.json").read_text())
