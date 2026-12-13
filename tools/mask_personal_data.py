"""Mask personal and business contact data in StanForD 2010 test files.

The data is changed textually (regular expressions over the raw text), never by
re-serialising the XML, so byte order mark, indentation, line endings and every
element outside the contact fields stay byte-for-byte identical.

Masked leaf elements (only when they carry text; empty elements stay as they are):

==============  ===================================================
FirstName       ``Operator`` (operator) / ``Contact`` (any other)
LastName        ``<n>`` (operator key, or order of appearance)
Email           ``operator<n>@example.invalid`` / ``contact<n>@...``
Phone, Fax      ``0000000``
Street, City,   ``masked``
Province,
Country
BusinessName    ``Business <n>`` (order of first appearance per file)
BusinessID      ``000000``
==============  ===================================================

Values that already match the mask are left alone, so the script is idempotent.

Usage::

    python tools/mask_personal_data.py tests/data/HPR_*.hpr          # rewrite in place
    python tools/mask_personal_data.py --check tests/data/HPR_*.hpr  # exit 1 if unmasked
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

# tag -> regular expression a masked value must match
MASKED_PATTERNS: dict[str, re.Pattern[str]] = {
    "FirstName": re.compile(r"(Operator|Contact)"),
    "LastName": re.compile(r"[0-9]+"),
    "Email": re.compile(r"(operator|contact)[0-9]+@example\.invalid"),
    "Phone": re.compile(r"0000000"),
    "Fax": re.compile(r"0000000"),
    "Street": re.compile(r"masked"),
    "City": re.compile(r"masked"),
    "Province": re.compile(r"masked"),
    "Country": re.compile(r"masked"),
    "BusinessName": re.compile(r"Business [0-9]+"),
    "BusinessID": re.compile(r"000000"),
}

_TAGS = "|".join(MASKED_PATTERNS)
_LEAF = re.compile(rf"(<({_TAGS})(?:\s[^>]*)?>)([^<]*)(</\2>)")
_OPERATOR = re.compile(r"<OperatorDefinition>.*?</OperatorDefinition>", re.DOTALL)
_OPERATOR_KEY = re.compile(r"<OperatorKey>\s*([0-9]+)\s*</OperatorKey>")


def is_masked(tag: str, value: str) -> bool:
    return MASKED_PATTERNS[tag].fullmatch(value) is not None


class _Masker:
    """Per-file state: stable numbering of distinct values."""

    def __init__(self) -> None:
        self._seen: dict[tuple[str, str], int] = {}

    def number(self, tag: str, value: str) -> int:
        group = "Email" if tag == "Email" else tag
        key = (group, value)
        if key not in self._seen:
            self._seen[key] = 1 + sum(1 for g, _ in self._seen if g == group)
        return self._seen[key]

    def replacement(self, tag: str, value: str, operator: int | None) -> str:
        if tag == "FirstName":
            return "Operator" if operator is not None else "Contact"
        if tag == "LastName":
            return str(operator if operator is not None else self.number(tag, value))
        if tag == "Email":
            n = operator if operator is not None else self.number(tag, value)
            return f"{'operator' if operator is not None else 'contact'}{n}@example.invalid"
        if tag in ("Phone", "Fax"):
            return "0000000"
        if tag in ("Street", "City", "Province", "Country"):
            return "masked"
        if tag == "BusinessName":
            return f"Business {self.number(tag, value)}"
        return "000000"  # BusinessID

    def sub(self, text: str, operator: int | None) -> str:
        def repl(m: re.Match[str]) -> str:
            tag, value = m.group(2), m.group(3)
            if not value.strip() or is_masked(tag, value):
                return m.group(0)
            return m.group(1) + self.replacement(tag, value, operator) + m.group(4)

        return _LEAF.sub(repl, text)


def mask_text(text: str) -> str:
    masker = _Masker()

    def operator_block(m: re.Match[str]) -> str:
        key = _OPERATOR_KEY.search(m.group(0))
        return masker.sub(m.group(0), int(key.group(1)) if key else None)

    text = _OPERATOR.sub(operator_block, text)
    return masker.sub(text, None)


def find_unmasked(text: str) -> list[tuple[str, int]]:
    """Return (tag, line number) of every text-bearing contact element that is not masked."""
    out = []
    for m in _LEAF.finditer(text):
        tag, value = m.group(2), m.group(3)
        if value.strip() and not is_masked(tag, value):
            out.append((tag, text.count("\n", 0, m.start()) + 1))
    return out


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--check", action="store_true", help="only report, change nothing")
    args = ap.parse_args(argv)
    dirty = 0
    for path in args.files:
        raw = path.read_bytes()
        text = raw.decode("utf-8")  # a BOM stays in the string as U+FEFF
        masked = mask_text(text)
        changed = masked != text
        dirty += changed
        state = ("WOULD CHANGE" if args.check else "changed") if changed else "ok"
        print(f"{state}: {path.name}")
        if changed and not args.check:
            path.write_bytes(masked.encode("utf-8"))
    return 1 if args.check and dirty else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
