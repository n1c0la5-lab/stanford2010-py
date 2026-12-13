"""Independent reference counts for the test files (does NOT import the package).

Two unrelated methods are run on the same file and must agree:

1. plain text / regular expressions over the raw bytes (what ``grep -c`` would do),
2. ``xml.etree.ElementTree`` with namespace-qualified paths.

The numbers printed here are the hard-coded expected values in
``tests/test_reference_values.py``.  Usage::

    python tools/reference_counts.py tests/data/HPR_*.hpr
"""

from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from decimal import Decimal
from pathlib import Path

NS = "{urn:skogforsk:stanford2010}"
VOL_RE = r'logVolumeCategory="%s"[^>]*>([0-9.]+)<'


def by_regex(text: str) -> dict[str, object]:
    stems = text.split("<Stem>")[1:]
    out: dict[str, object] = {
        "stems": text.count("<Stem>"),
        "logs": text.count("<Log>"),
        "stems_with_coordinate": sum("<StemCoordinates" in s.split("</Stem>")[0] for s in stems),
        "stems_with_crane_tip": sum("Crane tip position" in s.split("</Stem>")[0] for s in stems),
        "multi_tree_processing_stems": text.count("<ProcessingCategory>MultiTreeProcessing<"),
    }
    for cat in ("m3sob", "m3sub", "m3sobEstimated"):
        vals = re.findall(VOL_RE % cat, text)
        out[f"sum_{cat}"] = str(sum(Decimal(v) for v in vals))
    return out


def by_etree(path: Path) -> dict[str, object]:
    root = ET.parse(path).getroot()
    stems = root.findall(f".//{NS}Stem")
    out: dict[str, object] = {
        "stems": len(stems),
        "logs": len(root.findall(f".//{NS}Log")),
        "stems_with_coordinate": sum(
            1 for s in stems if s.find(f"{NS}StemCoordinates") is not None
        ),
        "stems_with_crane_tip": sum(
            1
            for s in stems
            if any(
                c.get("receiverPosition", "").startswith("Crane tip")
                for c in s.findall(f"{NS}StemCoordinates")
            )
        ),
        "multi_tree_processing_stems": sum(
            1 for s in stems if s.findtext(f"{NS}ProcessingCategory") == "MultiTreeProcessing"
        ),
    }
    for cat in ("m3sob", "m3sub", "m3sobEstimated"):
        vals = [
            Decimal(v.text or "0")
            for v in root.findall(f".//{NS}Log/{NS}LogVolume")
            if v.get("logVolumeCategory") == cat
        ]
        out[f"sum_{cat}"] = str(sum(vals))
    return out


def main(argv: list[str]) -> int:
    bad = 0
    for arg in argv:
        path = Path(arg)
        text = path.read_bytes().decode("utf-8-sig")
        a, b = by_regex(text), by_etree(path)
        agree = {k: Decimal(str(a[k])) == Decimal(str(b[k])) for k in a}
        flag = "OK " if all(agree.values()) else "DIFF"
        bad += flag == "DIFF"
        print(f"{flag} {path.name}\n    regex : {a}\n    etree : {b}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
