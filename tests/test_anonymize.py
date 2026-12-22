"""Gate: ``sfr export --anonymize`` leaves no personal value of the input in any output.

The test files are already masked, so a synthetic file is made from ``HPR_V0303_MaxiXT_0116``
with invented, obviously fictitious personal values in the contact fields. Object and
sub-object names get invented values too: they must come through unchanged.
"""

from __future__ import annotations

import gzip
import json
import re
from pathlib import Path

import pytest
import xmlschema

from conftest import DATA
from stanford2010.anonymize import anonymize_document, personal_values
from stanford2010.cli import main
from stanford2010.errors import StanfordError
from stanford2010.reader import parse_hpr, read_hpr
from stanford2010.summary import summarize

XT = DATA / "HPR_V0303_MaxiXT_0116_20240424.hpr"
SCHEMA_33 = Path(__file__).parent / "schemas" / "3.3" / "HarvestedProduction_V3p3.xsd"

#: tag -> invented value, written into the first empty element of that tag (machine owner)
INVENTED_EMPTY = {
    "FirstName": "Testbesitzerin",
    "LastName": "Musterfrau",
    "Street": "Erfundener Weg 12",
    "City": "Fiktivhausen",
    "Province": "Nirgendland",
    "Country": "Utopia",
    "Phone": "+00 0000 4711",
    "Fax": "+00 0000 4712",
    "Email": "testbesitzerin.musterfrau@fiktiv.example",
    "BusinessID": "FIKTIV-4711",
}
OPERATOR = ("Testfahrer", "Beispiel", "testfahrer.beispiel@fiktiv.example")
BUSINESS = "Beispielforst Fiktiv GmbH"
#: Not personal: kept by --anonymize (decision 2026-12-22, they name stand and cut).
OBJECT = "Abteilung 412 b"
SUB_OBJECT = "Endnutzung Nordhang"
PERSONAL = {*INVENTED_EMPTY.values(), *OPERATOR, BUSINESS}
#: Single words that must not survive either (catches partial copies).
WORDS = {
    "Testbesitzerin",
    "Musterfrau",
    "Testfahrer",
    "Beispiel",
    "Fiktiv",
    "4711",
    "fiktiv.example",
}


def _once(data: bytes, old: bytes, new: bytes) -> bytes:
    assert old in data, old
    return data.replace(old, new, 1)


def synthetic() -> bytes:
    data = XT.read_bytes()
    for tag, value in INVENTED_EMPTY.items():
        data = _once(data, f"<{tag} />".encode(), f"<{tag}>{value}</{tag}>".encode())
    data = _once(
        data,
        b"<FirstName>Operator</FirstName>\n        <LastName>3</LastName>",
        f"<FirstName>{OPERATOR[0]}</FirstName>\n        <LastName>{OPERATOR[1]}</LastName>\n"
        f"        <Email>{OPERATOR[2]}</Email>".encode(),
    )
    data = _once(
        data,
        b"<BusinessName>Business 1</BusinessName>",
        f"<BusinessName>{BUSINESS}</BusinessName>".encode(),
    )
    data = re.sub(
        rb"<ObjectName>[^<]*</ObjectName>",
        f"<ObjectName>{OBJECT}</ObjectName>".encode(),
        data,
        count=1,
    )
    data = re.sub(
        rb"<SubObjectName>[^<]*</SubObjectName>",
        f"<SubObjectName>{SUB_OBJECT}</SubObjectName>".encode(),
        data,
        count=1,
    )
    return data


def hits(folder: Path) -> list[str]:
    """Every (file, value) where a personal value occurs in an output file, case-insensitive."""
    found = []
    for path in sorted(folder.iterdir()):
        text = path.read_bytes().decode("utf-8", errors="replace").lower()
        found += [f"{path.name}: {v}" for v in sorted(PERSONAL | WORDS) if v.lower() in text]
    return found


@pytest.fixture
def source(tmp_path: Path) -> Path:
    path = tmp_path / "in" / "synthetic.hpr"
    path.parent.mkdir()
    path.write_bytes(synthetic())
    return path


def test_synthetic_file_carries_every_invented_value(source: Path) -> None:
    """Precondition: the input really holds the values the scan looks for."""
    assert personal_values(source.read_bytes()) == PERSONAL
    assert parse_hpr(source.read_bytes()).objects[0].name == OBJECT
    copy = source.parent / "copy"
    copy.mkdir()
    (copy / "in.hpr").write_bytes(source.read_bytes())
    assert len(hits(copy)) == len(PERSONAL | WORDS)  # the scan finds every value when it is there
    assert xmlschema.XMLSchema10(str(SCHEMA_33), allow="local").is_valid(str(source))


def test_without_anonymize_no_copy_and_no_contact_data(source: Path, tmp_path: Path) -> None:
    out = tmp_path / "plain"
    assert main(["export", str(source), "--out", str(out)]) == 0
    assert not (out / "anonymized.hpr").exists()
    assert hits(out) == []


def test_anonymized_export_contains_no_personal_value(source: Path, tmp_path: Path) -> None:
    out = tmp_path / "anon"
    assert main(["export", str(source), "--out", str(out), "--anonymize"]) == 0
    names = sorted(p.name for p in out.iterdir())
    assert names == [
        "anonymized.hpr", "logs.csv", "lot.json", "stems.csv", "stems.geojson", "summary.json",
    ]  # fmt: skip
    assert hits(out) == []
    lot = json.loads((out / "lot.json").read_text())
    assert lot["anonymized"] is True and lot["objects"][0]["name"] == OBJECT
    copy = (out / "anonymized.hpr").read_text()
    assert f"<ObjectName>{OBJECT}</ObjectName>" in copy
    assert f"<SubObjectName>{SUB_OBJECT}</SubObjectName>" in copy


def test_anonymized_copy_is_valid_and_keeps_the_data(source: Path, tmp_path: Path) -> None:
    out = tmp_path / "anon"
    assert main(["export", str(source), "--out", str(out), "--anonymize"]) == 0
    copy = out / "anonymized.hpr"
    assert xmlschema.XMLSchema10(str(SCHEMA_33), allow="local").is_valid(str(copy))
    assert personal_values(copy.read_bytes()) == set()
    before, after = summarize(read_hpr(source)), summarize(read_hpr(copy))
    for s in (before, after):
        s.pop("source")
    assert before == after
    # only the masked lines differ
    changed = [
        (a, b)
        for a, b in zip(
            source.read_bytes().splitlines(), copy.read_bytes().splitlines(), strict=True
        )
        if a != b
    ]
    assert len(changed) == len(PERSONAL)


def test_compressed_input(source: Path, tmp_path: Path) -> None:
    packed = tmp_path / "in" / "synthetic.hprz"
    packed.write_bytes(gzip.compress(source.read_bytes()))
    out = tmp_path / "anon"
    assert main(["export", str(packed), "--out", str(out), "--anonymize"]) == 0
    assert hits(out) == []
    assert (out / "anonymized.hpr").read_bytes().startswith((b"<?xml", b"\xef\xbb\xbf<?xml"))


def test_a_field_the_text_rules_miss_stops_the_export(source: Path, tmp_path: Path) -> None:
    """A prefixed element is not seen by the text rules; the check on the result catches it."""
    prefixed = _once(
        source.read_bytes(),
        f"<City>{INVENTED_EMPTY['City']}</City>".encode(),
        b'<sf:City xmlns:sf="urn:skogforsk:stanford2010">Fiktivhausen</sf:City>',
    )
    with pytest.raises(StanfordError, match="personal value"):
        anonymize_document(prefixed)
    source.write_bytes(prefixed)
    out = tmp_path / "anon"
    assert main(["export", str(source), "--out", str(out), "--anonymize"]) == 1
    assert not out.exists()  # nothing written


def test_lot_json_without_anonymize_keeps_object_name() -> None:
    report = parse_hpr(synthetic())
    assert report.objects[0].name == OBJECT
