"""Mask personal and business contact data in StanForD 2010 files (``sfr export --anonymize``).

The text is changed with regular expressions over the raw document, never by re-serialising
the XML, so byte order mark, indentation, line endings and every element outside the masked
fields stay byte-for-byte identical.

Contact fields (``ContactInformationType`` of the schema: operator, machine owner, logging
contractor, forest owner, organisations), masked only when they carry text:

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

Free-text names (:func:`anonymize_text` only): ``ObjectName`` and ``SubObjectName`` become
``Object <n>`` / ``Sub-object <n>``, ``TextFromMachine`` becomes ``masked``. These are no
contact fields, but harvesting objects are often named after the forest owner, and the test
files show person-like object names.

Values that already match the mask are left alone, so masking is idempotent.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from .errors import StanfordError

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
#: Free-text names masked by :func:`anonymize_text` in addition to the contact fields.
NAME_PATTERNS: dict[str, re.Pattern[str]] = {
    "ObjectName": re.compile(r"Object [0-9]+"),
    "SubObjectName": re.compile(r"Sub-object [0-9]+"),
    "TextFromMachine": re.compile(r"masked"),
}
_ALL_PATTERNS = {**MASKED_PATTERNS, **NAME_PATTERNS}

_OPERATOR = re.compile(r"<OperatorDefinition>.*?</OperatorDefinition>", re.DOTALL)
_OPERATOR_KEY = re.compile(r"<OperatorKey>\s*([0-9]+)\s*</OperatorKey>")
_ENCODING = re.compile(rb"""^(?:\xef\xbb\xbf)?<\?xml[^>]*encoding=["']([A-Za-z0-9._-]+)["']""")


def _leaf(tags: list[str]) -> re.Pattern[str]:
    return re.compile(rf"(<({'|'.join(tags)})(?:\s[^>]*)?>)([^<]*)(</\2>)")


_CONTACT_LEAF = _leaf(list(MASKED_PATTERNS))
_NAME_LEAF = _leaf(list(NAME_PATTERNS))


def is_masked(tag: str, value: str) -> bool:
    return _ALL_PATTERNS[tag].fullmatch(value) is not None


class _Masker:
    """Per-file state: stable numbering of distinct values."""

    def __init__(self) -> None:
        self._seen: dict[tuple[str, str], int] = {}

    def number(self, tag: str, value: str) -> int:
        key = (tag, value)
        if key not in self._seen:
            self._seen[key] = 1 + sum(1 for g, _ in self._seen if g == tag)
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
        if tag in ("Street", "City", "Province", "Country", "TextFromMachine"):
            return "masked"
        if tag == "BusinessName":
            return f"Business {self.number(tag, value)}"
        if tag == "ObjectName":
            return f"Object {self.number(tag, value)}"
        if tag == "SubObjectName":
            return f"Sub-object {self.number(tag, value)}"
        return "000000"  # BusinessID

    def sub(self, pattern: re.Pattern[str], text: str, operator: int | None) -> str:
        def repl(m: re.Match[str]) -> str:
            tag, value = m.group(2), m.group(3)
            if not value.strip() or is_masked(tag, value):
                return m.group(0)
            return m.group(1) + self.replacement(tag, value, operator) + m.group(4)

        return pattern.sub(repl, text)


def mask_text(text: str) -> str:
    """Mask the contact fields (the rule used for the test files in ``tests/data``)."""
    masker = _Masker()

    def operator_block(m: re.Match[str]) -> str:
        key = _OPERATOR_KEY.search(m.group(0))
        return masker.sub(_CONTACT_LEAF, m.group(0), int(key.group(1)) if key else None)

    text = _OPERATOR.sub(operator_block, text)
    return masker.sub(_CONTACT_LEAF, text, None)


def anonymize_text(text: str) -> str:
    """Mask the contact fields and the free-text names of harvesting objects."""
    return _Masker().sub(_NAME_LEAF, mask_text(text), None)


def find_unmasked(text: str) -> list[tuple[str, int]]:
    """Return (tag, line number) of every text-bearing contact element that is not masked."""
    out = []
    for m in _CONTACT_LEAF.finditer(text):
        tag, value = m.group(2), m.group(3)
        if value.strip() and not is_masked(tag, value):
            out.append((tag, text.count("\n", 0, m.start()) + 1))
    return out


def personal_values(data: bytes) -> set[str]:
    """Every unmasked value of a masked field in the parsed document (namespace-agnostic)."""
    root = ET.fromstring(data)
    out = set()
    for el in root.iter():
        tag = el.tag.rsplit("}", 1)[-1]
        value = (el.text or "").strip()
        if tag in _ALL_PATTERNS and value and not is_masked(tag, value):
            out.add(value)
    return out


def anonymize_document(data: bytes) -> bytes:
    """Return an anonymized copy of an (uncompressed) StanForD document.

    The result is parsed again; if any masked field still carries an unmasked value (for
    example an element written with a namespace prefix that the text rules do not see), an
    error is raised instead of returning a copy that only looks anonymized.
    """
    m = _ENCODING.match(data)
    encoding = m.group(1).decode("ascii") if m else "utf-8"
    try:
        text = data.decode(encoding)
    except (LookupError, UnicodeDecodeError) as exc:
        raise StanfordError(f"cannot anonymize: text is not valid {encoding}") from exc
    out = anonymize_text(text).encode(encoding)
    try:
        left = personal_values(out)
    except ET.ParseError as exc:
        raise StanfordError(f"cannot anonymize: {exc}") from exc
    if left:
        raise StanfordError(
            f"cannot anonymize: {len(left)} personal value(s) left after masking; nothing written"
        )
    return out
