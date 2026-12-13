"""Gate: fixed expected values, determined independently of the package.

Origin of every number below: ``python tools/reference_counts.py tests/data/HPR_*.hpr``.
That script does not import the package; it counts with (1) plain regular expressions over
the raw text (equivalent to ``grep -c``) and (2) ``xml.etree`` with namespace paths, and
prints DIFF if the two disagree. All seven files agreed (run recorded in the PR notes).
Stems = ``<Stem>`` elements; logs = ``<Log>`` elements; with coordinate = stems containing a
``<StemCoordinates>`` element; volume sums = sum of ``<LogVolume>`` values whose
``logVolumeCategory`` is exactly the named category. The 59/105 and 141/6 numbers also match
the file descriptions of the upstream project.
"""

from __future__ import annotations

import pytest

from conftest import DATA
from stanford2010 import read_hpr
from stanford2010.summary import summarize

# name: (version, manufacturer, stems, logs, with_coord, with_crane_tip, multi_tree_processing,
#        sum m3sob, sum m3sub, sum m3sobEstimated)
EXPECTED = {
    "HPR_V0201_MaxiXplorer_0310_20170309.hpr": ("2.1", "Komatsu Forest", 9, 40, 9, 9, 0, 3.0863, 2.7320, 0.0),
    "HPR_V0300_TimberMaticH_020125_20210211.hpr": ("3.0", "John Deere", 31, 57, 31, 0, 0, 3.116, 2.749, 0.0),
    "HPR_V0302_TimberMaticH_020513_20240117.hpr": ("3.2", "John Deere", 37, 121, 37, 0, 0, 21.199, 19.158, 0.0),
    "HPR_V0303_MaxiXplorer_031900_20200320_MTPS.hpr": ("3.3", "Komatsu Forest", 4, 6, 4, 4, 2, 0.6325, 0.5665, 0.0310),
    "HPR_V0303_MaxiXplorer_0324_20220424.hpr": ("3.3", "Komatsu Forest", 5, 9, 5, 5, 0, 0.7384, 0.6539, 0.0),
    "HPR_V0303_MaxiXT_0116_20240424.hpr": ("3.3", "Komatsu Forest", 59, 105, 59, 59, 0, 7.7460, 6.9681, 0.0),
    "HPR_V0306_TimberMaticH_021015_20241119.hpr": ("3.6", "John Deere", 141, 159, 141, 0, 6, 9.594, 8.712, 0.080),
}  # fmt: skip


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_all_seven_files_match_reference(name: str) -> None:
    version, maker, stems, logs, coord, crane, multi, sob, sub, sob_est = EXPECTED[name]
    report = read_hpr(DATA / name)
    summ = summarize(report)
    cat = summ["logs"]["volume_m3_by_category"]
    assert report.version == version
    assert report.machine.manufacturer == maker
    assert len(report.stems) == stems
    assert len(report.logs) == logs
    assert sum(1 for s in report.stems if s.position is not None) == coord
    assert summ["stems"]["without_coordinate"] == stems - coord
    assert sum(1 for s in report.stems if s.coordinates.get("crane_tip")) == crane
    assert sum(1 for s in report.stems if s.processing_category == "MultiTreeProcessing") == multi
    assert cat["m3sob"] == pytest.approx(sob, abs=1e-6)
    assert cat["m3sub"] == pytest.approx(sub, abs=1e-6)
    assert cat.get("m3sobEstimated", 0.0) == pytest.approx(sob_est, abs=1e-6)


def test_at_least_two_manufacturers_covered() -> None:
    assert {v[1] for v in EXPECTED.values()} == {"Komatsu Forest", "John Deere"}


def test_crane_tip_preferred_else_machine() -> None:
    xt = read_hpr(DATA / "HPR_V0303_MaxiXT_0116_20240424.hpr")
    assert {s.position.source for s in xt.stems if s.position} == {"crane_tip"}
    # the machine position is still available next to it
    assert all("machine" in s.coordinates for s in xt.stems)
    deere = read_hpr(DATA / "HPR_V0306_TimberMaticH_021015_20241119.hpr")
    assert {s.position.source for s in deere.stems if s.position} == {"machine"}


def test_units_come_from_header_and_are_normalised() -> None:
    r = read_hpr(DATA / "HPR_V0303_MaxiXT_0116_20240424.hpr")
    assert (r.units.diameter, r.units.length, r.units.volume) == ("mm", "cm", "m3")
    first = r.logs[0]
    assert first.length_m is not None and 0.5 < first.length_m < 30  # cm in file, m here


def test_species_and_product_names_resolved() -> None:
    r = read_hpr(DATA / "HPR_V0303_MaxiXT_0116_20240424.hpr")
    assert {s.species_name for s in r.stems} == {"FURU", "GRAN"}
    assert all(log.product_name for log in r.logs)
    assert {log.product_name for log in r.logs} >= {"Massev_FSC", "Unclassified"}
