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

The rules live in the package (``stanford2010.anonymize``, also used by
``sfr export --anonymize``); this script applies them to files in place.

Usage::

    python tools/mask_personal_data.py tests/data/HPR_*.hpr          # rewrite in place
    python tools/mask_personal_data.py --check tests/data/HPR_*.hpr  # exit 1 if unmasked
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from stanford2010.anonymize import MASKED_PATTERNS, find_unmasked, is_masked, mask_text

__all__ = ["MASKED_PATTERNS", "find_unmasked", "is_masked", "mask_text"]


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
