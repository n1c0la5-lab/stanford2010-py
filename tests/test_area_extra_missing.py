"""Runs with and without the ``[area]`` extra: the core must not need shapely/pyproj."""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

import pytest

from conftest import DATA
from stanford2010 import StanfordAreaExtraError
from stanford2010.area import require_area_extra
from stanford2010.cli import main

XT = DATA / "HPR_V0303_MaxiXT_0116_20240424.hpr"


def test_extra_is_installed_where_ci_requires_it() -> None:
    """In the CI leg that installs ``[area]`` (SFR_REQUIRE_AREA=1) the stage-2 tests must run.

    Without this check a broken install would make ``importorskip`` skip them silently.
    """
    if not os.environ.get("SFR_REQUIRE_AREA"):
        pytest.skip("[area] extra not required in this environment")
    shapely = importlib.import_module("shapely")
    importlib.import_module("pyproj")
    assert int(shapely.__version__.split(".")[0]) >= 2


@pytest.mark.parametrize("missing", ["shapely", "pyproj"])
def test_missing_extra_gives_install_hint(monkeypatch: pytest.MonkeyPatch, missing: str) -> None:
    monkeypatch.setitem(sys.modules, missing, None)  # makes "import <missing>" fail
    with pytest.raises(StanfordAreaExtraError, match=r"pip install 'stanford2010\[area\]'"):
        require_area_extra()


@pytest.mark.parametrize("command", ["area", "verify"])
def test_cli_without_extra_is_a_clear_error(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    command: str,
) -> None:
    monkeypatch.setitem(sys.modules, "shapely", None)
    argv = [command, str(XT), "--out", str(tmp_path / "o")]
    if command == "verify":
        argv += ["--area", str(tmp_path / "a.geojson")]
    assert main(argv) == 2
    err = capsys.readouterr().err
    assert "pip install 'stanford2010[area]'" in err
    assert not (tmp_path / "o").exists()


def test_core_commands_do_not_import_the_extra(monkeypatch: pytest.MonkeyPatch) -> None:
    """summary/export work although shapely and pyproj cannot be imported."""
    monkeypatch.setitem(sys.modules, "shapely", None)
    monkeypatch.setitem(sys.modules, "pyproj", None)
    assert main(["summary", str(XT)]) == 0


def test_export_with_area_without_extra_writes_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setitem(sys.modules, "shapely", None)
    assert main(["export", str(XT), "--out", str(tmp_path / "o"), "--with-area"]) == 1
    assert "pip install 'stanford2010[area]'" in capsys.readouterr().err
    assert not (tmp_path / "o").exists()
    assert main(["export", str(XT), "--out", str(tmp_path / "p")]) == 0  # lot.json needs no extra
    assert (tmp_path / "p" / "lot.json").exists()
