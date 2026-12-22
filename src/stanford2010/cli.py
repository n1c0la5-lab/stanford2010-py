"""Command line: ``sfr summary``, ``sfr export``, ``sfr area``, ``sfr verify``."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .area import (
    DEFAULT_COMPUTED_RADIUS_M,
    DEFAULT_GAP_M,
    DEFAULT_REACH_RADIUS_M,
    DEFAULT_TIP_RADIUS_M,
    build_area,
    dumps_geojson,
    load_positions,
)
from .errors import StanfordError
from .export import export_report
from .reader import parse_hpr, read_file, read_hpr
from .summary import format_table, summarize


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sfr", description="Read StanForD 2010 harvester files.")
    p.add_argument("--version", action="version", version=f"sfr {__version__}")
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("summary", help="print a summary of one or more .hpr/.hprz files")
    s.add_argument("files", nargs="+", type=Path)
    s.add_argument("--json", action="store_true", help="print JSON instead of a table")
    e = sub.add_parser(
        "export", help="write stems.geojson, stems.csv, logs.csv, summary.json, lot.json"
    )
    e.add_argument("files", nargs="+", type=Path)
    e.add_argument("--out", required=True, type=Path, help="output folder")
    e.add_argument(
        "--anonymize", action="store_true",
        help="also write anonymized.hpr (names, e-mail, phone, addresses, business name/ID "
        "and object names masked) and leave object names out of lot.json",
    )  # fmt: skip
    e.add_argument(
        "--with-area", action="store_true",
        help="also write area.geojson with the default radii and put its size into lot.json "
        "(needs stanford2010[area])",
    )  # fmt: skip
    a = sub.add_parser(
        "area",
        help="harvest area from stem positions -> area.geojson (needs stanford2010[area])",
    )
    a.add_argument("files", nargs="+", type=Path)
    a.add_argument("--out", required=True, type=Path, help="output folder")
    a.add_argument(
        "--tip-radius", type=float, default=DEFAULT_TIP_RADIUS_M, metavar="M",
        help="radius around a crane tip position in metres (default %(default)s)",
    )  # fmt: skip
    a.add_argument(
        "--reach-radius", type=float, default=DEFAULT_REACH_RADIUS_M, metavar="M",
        help="radius around a machine position in metres (default %(default)s)",
    )  # fmt: skip
    a.add_argument(
        "--computed-radius", type=float, default=DEFAULT_COMPUTED_RADIUS_M, metavar="M",
        help="radius around a computed crane tip in metres (default %(default)s)",
    )  # fmt: skip
    a.add_argument(
        "--gap", type=float, default=DEFAULT_GAP_M, metavar="M",
        help="close gaps up to about twice this width, in metres (default %(default)s; 0 = off)",
    )  # fmt: skip
    a.add_argument(
        "--producer-country", metavar="XX", default=None,
        help="set ProducerCountry in area.geojson (ISO 3166-1 alpha-2, capitals, e.g. NO); "
        "left out if not given",
    )  # fmt: skip
    v = sub.add_parser(
        "verify",
        help="compare stems with a declared area; exit 1 if stems are outside "
        "(needs stanford2010[area])",
    )
    v.add_argument("files", nargs="+", type=Path)
    v.add_argument(
        "--area", required=True, action="append", type=Path, metavar="GEOJSON",
        help="declared area (Polygon/MultiPolygon, Feature or FeatureCollection); repeatable",
    )  # fmt: skip
    v.add_argument("--out", required=True, type=Path, help="output folder")
    v.add_argument(
        "--tolerance", type=float, default=None, metavar="M",
        help="metres outside that still count as edge (default: radius of the position source)",
    )  # fmt: skip
    v.add_argument("--tip-radius", type=float, default=DEFAULT_TIP_RADIUS_M, metavar="M")
    v.add_argument("--reach-radius", type=float, default=DEFAULT_REACH_RADIUS_M, metavar="M")
    v.add_argument(
        "--computed-radius", type=float, default=DEFAULT_COMPUTED_RADIUS_M, metavar="M",
        help="radius around a computed crane tip in metres (default %(default)s)",
    )  # fmt: skip
    v.add_argument(
        "--crs", default=None, metavar="EPSG:N",
        help="coordinate system of the declared area, e.g. EPSG:3844 for Stereo 70 "
        "(default: WGS84 longitude/latitude)",
    )  # fmt: skip
    return p


def _area_command(args: argparse.Namespace) -> int:
    """``sfr area``: exit 0 on success, 2 if no area could be produced (nothing is written)."""
    try:
        positions = load_positions(args.files)
        result = build_area(
            positions,
            args.tip_radius,
            args.reach_radius,
            args.gap,
            args.producer_country,
            args.computed_radius,
        )
    except StanfordError as exc:
        print(f"sfr: error: {exc}", file=sys.stderr)
        return 2
    props = result.properties
    args.out.mkdir(parents=True, exist_ok=True)
    target = args.out / "area.geojson"
    target.write_text(dumps_geojson(result.geojson) + "\n", "utf-8")
    print(f"area: {result.area_ha:.4f} ha in {result.parts} part(s)  ({props['projection']})")
    print(
        f"  stems: {props['stems_total']} total, {props['stems_used']} used, "
        f"{props['stems_without_coordinate']} without coordinate"
    )
    print(f"  position sources: {props['position_sources']}")
    print(
        f"  assumed radii: crane tip {props['tip_radius_m']:g} m, "
        f"computed tip {props['computed_radius_m']:g} m, "
        f"machine {props['reach_radius_m']:g} m; gap closing {props['gap_m']:g} m"
    )
    if props["stems_without_coordinate"]:
        print("  note: stems without coordinate are not part of the area")
    print(f"  wrote {target}")
    return 0


def _verify_command(args: argparse.Namespace) -> int:
    """``sfr verify``: 0 all stems inside or at the edge, 1 stems outside, 2 cannot run."""
    from .verify import findings_geojson, load_declared, summary_json, verify_positions

    try:
        positions = load_positions(args.files)
        declared = [g for path in args.area for g in load_declared(path)]
        result = verify_positions(
            positions,
            declared,
            args.tolerance,
            args.tip_radius,
            args.reach_radius,
            args.computed_radius,
            args.crs,
        )
    except StanfordError as exc:
        print(f"sfr: error: {exc}", file=sys.stderr)
        return 2
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "verify.geojson").write_text(
        json.dumps(findings_geojson(result), indent=1) + "\n", "utf-8"
    )
    (args.out / "verify.json").write_text(
        json.dumps(summary_json(result), indent=2) + "\n", "utf-8"
    )
    tol = result["tolerance_m"]
    tol_text = f"{tol:g} m" if isinstance(tol, float | int) else (
        f"crane tip {tol['crane_tip']:g} m, computed tip {tol['crane_tip_computed']:g} m, "
        f"machine {tol['machine']:g} m"
    )  # fmt: skip
    print(
        f"verify: {result['stems_with_coordinate']} stems with coordinate against "
        f"{result['declared_polygons']} declared polygon(s), {result['declared_area_ha']:.4f} ha"
    )
    print(f"  inside: {result['inside']}   edge: {result['edge']}   outside: {result['outside']}")
    print(f"  largest distance: {result['max_distance_m']} m   (tolerance: {tol_text})")
    if result["stems_without_coordinate"]:
        print(
            f"  not checked: {result['stems_without_coordinate']} stem(s) without coordinate "
            "(not counted as inside)"
        )
    print(f"  result: {'PASSED' if result['passed'] else 'STEMS OUTSIDE THE DECLARED AREA'}")
    print(f"  wrote {args.out / 'verify.geojson'} and {args.out / 'verify.json'}")
    return 0 if result["passed"] else 1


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
    if args.command in ("area", "verify"):
        try:
            from .area import require_area_extra

            require_area_extra()
        except StanfordError as exc:
            print(f"sfr: error: {exc}", file=sys.stderr)
            return 2
        return _area_command(args) if args.command == "area" else _verify_command(args)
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
            raw = read_file(f)
            report = parse_hpr(raw, source=f.name)
            paths = export_report(
                report, d, source=raw, anonymize=args.anonymize, with_area=args.with_area
            )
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
