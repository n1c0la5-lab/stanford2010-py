"""Command line: ``sfr summary FILE...`` and ``sfr export FILE... --out DIR``."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .errors import StanfordError
from .export import export_report
from .reader import read_hpr
from .summary import format_table, summarize


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sfr", description="Read StanForD 2010 harvester files.")
    p.add_argument("--version", action="version", version=f"sfr {__version__}")
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("summary", help="print a summary of one or more .hpr/.hprz files")
    s.add_argument("files", nargs="+", type=Path)
    s.add_argument("--json", action="store_true", help="print JSON instead of a table")
    e = sub.add_parser("export", help="write stems.geojson, stems.csv, logs.csv, summary.json")
    e.add_argument("files", nargs="+", type=Path)
    e.add_argument("--out", required=True, type=Path, help="output folder")
    return p


def _out_dirs(files: list[Path], out: Path) -> list[Path] | None:
    if len(files) == 1:
        return [out]
    names = [f.name.split(".")[0] for f in files]
    if len(set(names)) != len(names):
        return None
    return [out / n for n in names]


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    failed = 0
    if args.command == "summary":
        results = []
        for f in args.files:
            try:
                results.append(summarize(read_hpr(f)))
            except StanfordError as exc:
                print(f"sfr: error: {f.name}: {exc}", file=sys.stderr)
                failed += 1
        if args.json:
            if results:
                print(json.dumps(results[0] if len(args.files) == 1 else results, indent=2))
        else:
            print("\n\n".join(format_table(r) for r in results))
        return 1 if failed else 0

    dirs = _out_dirs(args.files, args.out)
    if dirs is None:
        print("sfr: error: input files share a base name; export them separately", file=sys.stderr)
        return 2
    for f, d in zip(args.files, dirs, strict=True):
        try:
            report = read_hpr(f)
            paths = export_report(report, d)
        except StanfordError as exc:
            print(f"sfr: error: {f.name}: {exc}", file=sys.stderr)
            failed += 1
            continue
        no_coord = summarize(report)["stems"]["without_coordinate"]
        print(f"{f.name}: wrote {', '.join(p.name for p in paths)} to {d}")
        if no_coord:
            print(
                f"  note: {no_coord} stem(s) without coordinate are not in stems.geojson "
                "(they are in stems.csv)"
            )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
