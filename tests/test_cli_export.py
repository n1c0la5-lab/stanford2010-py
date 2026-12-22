from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from conftest import DATA
from stanford2010.cli import main

XT = DATA / "HPR_V0303_MaxiXT_0116_20240424.hpr"
DEERE = DATA / "HPR_V0306_TimberMaticH_021015_20241119.hpr"


def test_summary_prints_counter(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["summary", str(XT)]) == 0
    out = capsys.readouterr().out
    assert "stems: 59" in out and "stems without coordinate: 0" in out and "m3sob" in out


def test_summary_json_multiple_files(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["summary", "--json", str(XT), str(DEERE)]) == 0
    data = json.loads(capsys.readouterr().out)
    assert [d["stems"]["total"] for d in data] == [59, 141]


def test_export_single_file(tmp_path: Path) -> None:
    assert main(["export", str(XT), "--out", str(tmp_path)]) == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "logs.csv", "lot.json", "stems.csv", "stems.geojson", "summary.json",
    ]  # fmt: skip
    with (tmp_path / "stems.csv").open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 59 and rows[0]["coordinate_source"] == "crane_tip"
    with (tmp_path / "logs.csv").open(newline="", encoding="utf-8") as fh:
        log_rows = list(csv.DictReader(fh))
    assert len(log_rows) == 105
    # categories stay in separate columns
    assert {"volume_m3sob_m3", "volume_m3sub_m3"} <= set(log_rows[0])
    assert sum(float(r["volume_m3sob_m3"]) for r in log_rows) == pytest.approx(7.7460, abs=1e-6)


def test_export_multiple_files_use_subfolders(tmp_path: Path) -> None:
    assert main(["export", str(XT), str(DEERE), "--out", str(tmp_path)]) == 0
    assert (tmp_path / "HPR_V0303_MaxiXT_0116_20240424" / "stems.geojson").exists()
    assert (tmp_path / "HPR_V0306_TimberMaticH_021015_20241119" / "stems.csv").exists()


def test_bad_file_reports_and_exit_code(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bad = tmp_path / "bad.hpr"
    bad.write_text("<not-xml")
    assert main(["summary", str(bad), str(XT)]) == 1
    cap = capsys.readouterr()
    assert "bad.hpr: not well-formed XML" in cap.err
    assert "stems: 59" in cap.out  # the good file is still processed


def test_missing_file_is_clear(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["summary", str(tmp_path / "nope.hpr")]) == 1
    assert "cannot read file" in capsys.readouterr().err
