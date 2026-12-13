"""The test data must be exactly what SOURCE.md says it is (masked copy of the upstream files)."""

from __future__ import annotations

import hashlib
import re

from conftest import DATA


def test_masked_sha256_matches_source_md() -> None:
    table = dict(
        re.findall(
            r"\| `(HPR_[^`]+)` \| `[0-9a-f]{64}` \| `([0-9a-f]{64})` \|",
            (DATA / "SOURCE.md").read_text(),
        )
    )
    files = sorted(p.name for p in DATA.glob("HPR_*.hpr"))
    assert len(files) == 7
    assert sorted(table) == files
    for name in files:
        assert hashlib.sha256((DATA / name).read_bytes()).hexdigest() == table[name], name
