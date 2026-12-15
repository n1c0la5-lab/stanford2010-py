"""The test files must be valid against the official StanForD 2010 schemas (see schemas/SOURCE.md).

`xmlschema` is imported at module level on purpose: if it is missing, the run fails instead of
skipping these tests.
"""

from __future__ import annotations

import hashlib
import re
import xml.etree.ElementTree as ET
from functools import cache
from pathlib import Path

import pytest
import xmlschema

from conftest import DATA

SCHEMAS = Path(__file__).parent / "schemas"

# File -> StanForD version it declares. Written out so that no file can drop out unnoticed.
FILES = {
    "HPR_V0201_MaxiXplorer_0310_20170309.hpr": "2.1",
    "HPR_V0300_TimberMaticH_020125_20210211.hpr": "3.0",
    "HPR_V0302_TimberMaticH_020513_20240117.hpr": "3.2",
    "HPR_V0303_MaxiXT_0116_20240424.hpr": "3.3",
    "HPR_V0303_MaxiXplorer_031900_20200320_MTPS.hpr": "3.3",
    "HPR_V0303_MaxiXplorer_0324_20220424.hpr": "3.3",
    "HPR_V0306_TimberMaticH_021015_20241119.hpr": "3.6",
}
MAXI_XT = "HPR_V0303_MaxiXT_0116_20240424.hpr"


@cache
def schema(version: str) -> xmlschema.XMLSchema10:
    path = SCHEMAS / version / f"HarvestedProduction_V{version.replace('.', 'p')}.xsd"
    # "local": only local files may be loaded, so no network access.
    return xmlschema.XMLSchema10(str(path), allow="local")


def errors(content: bytes, version: str) -> list[str]:
    root = ET.fromstring(content)
    return [f"{e.path}: {e.reason}" for e in schema(version).iter_errors(root)]


def replace_once(content: bytes, old: bytes, new: bytes) -> bytes:
    assert old in content, old
    return content.replace(old, new, 1)


def test_schema_files_are_unmodified() -> None:
    table = dict(
        re.findall(r"\| `([^`]+\.xsd)` \| `([0-9a-f]{64})` \|", (SCHEMAS / "SOURCE.md").read_text())
    )
    on_disk = {
        p.relative_to(SCHEMAS).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in SCHEMAS.rglob("*.xsd")
    }
    assert len(on_disk) == 10
    assert on_disk == table


def test_every_test_file_is_validated() -> None:
    declared = {p.name: ET.parse(p).getroot().get("version") for p in DATA.glob("*.hpr")}
    assert declared == FILES


@pytest.mark.parametrize(("name", "version"), FILES.items())
def test_file_is_valid(name: str, version: str) -> None:
    assert errors((DATA / name).read_bytes(), version) == []


@pytest.mark.parametrize(("name", "version"), FILES.items())
def test_broken_copy_is_rejected(name: str, version: str) -> None:
    """Sabotage: one misspelled element name must be found, in every file and schema version."""
    content = (DATA / name).read_bytes()
    broken = replace_once(content, b"<StemKey>", b"<StemKeyX>")
    broken = replace_once(broken, b"</StemKey>", b"</StemKeyX>")
    found = errors(broken, version)
    assert len(found) == 1
    assert "StemKeyX" in found[0]


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        (b' diameterUnit="mm"', b"", "missing required attribute 'diameterUnit'"),
        (b' diameterUnit="mm"', b' diameterUnit="furlong"', "furlong"),
        (b"<DBH>", b"<DBH>x", "DBH"),
    ],
)
def test_other_defects_are_rejected(old: bytes, new: bytes, message: str) -> None:
    found = errors(replace_once((DATA / MAXI_XT).read_bytes(), old, new), "3.3")
    assert len(found) == 1
    assert message in found[0]


def test_schema_versions_are_not_interchangeable() -> None:
    """A 3.3 file uses elements that 3.0 does not know, so the matching schema matters."""
    found = errors((DATA / MAXI_XT).read_bytes(), "3.0")
    assert any("BoomPositioning" in e for e in found)
