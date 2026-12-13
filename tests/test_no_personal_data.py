"""Gate: no personal or contact data in the test files except the mask pattern.

Deliberately contains no real names: it only knows what a *masked* value looks like.
"""

from __future__ import annotations

import importlib.util
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from types import ModuleType

import pytest

from conftest import DATA

MASKED = {
    "FirstName": r"(Operator|Contact)",
    "LastName": r"[0-9]+",
    "Email": r"(operator|contact)[0-9]+@example\.invalid",
    "Phone": r"0000000",
    "Fax": r"0000000",
    "Street": r"masked",
    "City": r"masked",
    "Province": r"masked",
    "Country": r"masked",
    "BusinessName": r"Business [0-9]+",
    "BusinessID": r"000000",
}
FILES = sorted(DATA.glob("HPR_*.hpr"))


def _load_tool() -> ModuleType:
    path = Path(__file__).parent.parent / "tools" / "mask_personal_data.py"
    spec = importlib.util.spec_from_file_location("mask_personal_data", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_seven_files_are_checked() -> None:
    assert len(FILES) == 7


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name[:24])
def test_contact_fields_are_masked(path: Path) -> None:
    root = ET.parse(path).getroot()
    seen = 0
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        value = (el.text or "").strip()
        if tag in MASKED and value:
            seen += 1
            assert re.fullmatch(MASKED[tag], value), f"{path.name}: unmasked <{tag}>"
    assert seen > 0, "nothing was looked at: the check would pass on any file"
    # an e-mail address anywhere in the raw text (attribute, comment, other element)
    text = path.read_bytes().decode("utf-8")
    for addr in re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", text):
        assert addr.endswith("@example.invalid"), f"{path.name}: foreign e-mail address"


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name[:24])
def test_mask_tool_finds_nothing_left_to_do(path: Path) -> None:
    tool = _load_tool()
    text = path.read_bytes().decode("utf-8")
    assert tool.mask_text(text) == text
    assert tool.find_unmasked(text) == []


def test_mask_tool_masks_an_invented_record() -> None:
    tool = _load_tool()
    sample = (
        "<OperatorDefinition>\n\t<OperatorKey>7</OperatorKey>\n\t<ContactInformation>\n"
        "\t\t<FirstName>Alfa</FirstName>\n\t\t<LastName>Bravo</LastName>\n"
        "\t\t<Email>alfa@bravo.test</Email>\n\t\t<Phone>555</Phone>\n\t\t<Fax />\n"
        "\t\t<BusinessName>Charlie Ltd</BusinessName>\n\t\t<BusinessID>42</BusinessID>\n"
        "\t</ContactInformation>\n</OperatorDefinition>\n"
    )
    assert tool.find_unmasked(sample)
    out = tool.mask_text(sample)
    assert tool.find_unmasked(out) == []
    assert "<FirstName>Operator</FirstName>" in out and "<LastName>7</LastName>" in out
    assert "operator7@example.invalid" in out and "<Fax />" in out
    assert tool.mask_text(out) == out
    assert not any(w in out for w in ("Alfa", "Bravo", "Charlie", "555"))
