"""Summary of a harvest report: counts, volumes per category, species x product."""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any

from .crane import EXTENSION_UNIT_ASSUMED, MAX_ZERO_ANGLE_SHARE, check_boom
from .model import CRANE_TIP, CRANE_TIP_COMPUTED, HarvestReport


def _sum_by_category(volume_dicts: list[dict[str, float]]) -> dict[str, float]:
    parts: dict[str, list[float]] = defaultdict(list)
    for volumes in volume_dicts:
        for category, value in volumes.items():
            parts[category].append(value)
    return {c: round(math.fsum(v), 6) for c, v in sorted(parts.items())}


def position_quality(report: HarvestReport) -> dict[str, Any]:
    """How well do the stem positions support a check against a declared area?

    The rating follows a fixed rule without thresholds:

    * ``none``: no stem has a position (or there are no stems)
    * ``incomplete``: at least one stem has no position
    * ``crane_tip``: every stem has a crane tip, and the boom extension is not a constant
    * ``limited``: every stem has a position, but some only the machine position, or the
      crane tips rest on an extension that never changes
    """
    stems = report.stems
    used = [s.position.source for s in stems if s.position is not None]
    boom = check_boom(stems)
    tips = all(source in (CRANE_TIP, CRANE_TIP_COMPUTED) for source in used)
    fixed_reach = boom.stems_with_data > 1 and not boom.extension_varies
    if not used:
        rating = "none"
    elif len(used) < len(stems):
        rating = "incomplete"
    elif tips and not fixed_reach:
        rating = "crane_tip"
    else:
        rating = "limited"
    return {
        "rating": rating,
        "share_by_source": {c: round(used.count(c) / len(stems), 4) for c in sorted(set(used))},
        "stems_with_boom_data": boom.stems_with_data,
        "boom_data_usable": boom.usable,
        "boom_data_note": boom.reason,
        "boom_data_reasons": boom.reasons,
        "boom_data_warnings": boom.warnings,
        "boom_angle_zero_share": round(float(boom.zero_angle_share), 4),
        "boom_angle_zero_share_threshold": float(MAX_ZERO_ANGLE_SHARE),
        "boom_extension_spread_m": boom.extension_spread_m,
        "boom_extension_unit": {
            "value": EXTENSION_UNIT_ASSUMED,
            "assumed": True,
            "note": "centimetres as documented in the StanForD 2010 schema; "
            "not confirmed for every manufacturer",
        },
    }


def summarize(report: HarvestReport) -> dict[str, Any]:
    """Return a JSON-serialisable summary. Volume categories are never added together."""
    stems = report.stems
    logs = report.logs
    times = sorted(s.felled_at for s in stems if s.felled_at is not None)
    sources: dict[str, int] = defaultdict(int)
    without = 0
    for s in stems:
        pos = s.position
        if pos is None:
            without += 1
        else:
            sources[pos.source] += 1

    groups: dict[tuple[str, str], list[dict[str, float]]] = defaultdict(list)
    for log in logs:
        groups[(log.species_name or "?", log.product_name or "?")].append(log.volumes_m3)

    return {
        "source": report.source,
        "stanford_version": report.version,
        "units_in_file": {
            "diameter": report.units.diameter,
            "length": report.units.length,
            "volume": report.units.volume,
        },
        "output_units": {"diameter": "mm", "length": "m", "volume": "m3"},
        "machine": {
            "category": report.machine.category,
            "manufacturer": report.machine.manufacturer,
            "model": report.machine.model,
        },
        "file_created": report.created.isoformat() if report.created else None,
        "period": {
            "first_felled": times[0].isoformat() if times else None,
            "last_felled": times[-1].isoformat() if times else None,
            "stems_with_time": len(times),
        },
        "stems": {
            "total": len(stems),
            "single_tree": sum(1 for s in stems if s.multi_tree is False),
            "multi_tree": sum(1 for s in stems if s.multi_tree is True),
            "with_logs": sum(1 for s in stems if s.logs),
            "without_coordinate": without,
            "coordinate_source": dict(sorted(sources.items())),
        },
        "position_quality": position_quality(report),
        "logs": {
            "total": len(logs),
            "volume_m3_by_category": _sum_by_category([log.volumes_m3 for log in logs]),
        },
        "felled_stem_estimates_m3_by_category": _sum_by_category(
            [s.stem_volumes_m3 for s in stems if not s.logs]
        ),
        "by_species_and_product": [
            {
                "species": sp,
                "product": pr,
                "logs": len(vols),
                "volume_m3_by_category": _sum_by_category(vols),
            }
            for (sp, pr), vols in sorted(groups.items())
        ],
        "warnings": list(report.warnings),
    }


def _cell(volumes: dict[str, float], category: str) -> str:
    return f"{volumes[category]:.4f}" if category in volumes else "-"


def _boom_lines(quality: dict[str, Any]) -> list[str]:
    lines = [f"  boom data warning: {w}" for w in quality["boom_data_warnings"]]
    if quality["stems_with_boom_data"]:
        unit = quality["boom_extension_unit"]
        lines.append(f"  boom extension read in {unit['value']} (assumption: {unit['note']})")
    return lines


def format_table(summary: dict[str, Any]) -> str:
    """Human-readable console rendering of :func:`summarize`."""
    s = summary
    m = s["machine"]
    st = s["stems"]
    cats = sorted(s["logs"]["volume_m3_by_category"])
    lines = [
        f"{s['source']}  (StanForD {s['stanford_version']}, "
        f"{m['manufacturer'] or '?'} {m['model'] or '?'})",
        f"  felled: {s['period']['first_felled'] or 'n/a'} .. {s['period']['last_felled'] or 'n/a'}"
        f"  ({s['period']['stems_with_time']} stems with time)",
        f"  stems: {st['total']}  (single-tree {st['single_tree']}, multi-tree {st['multi_tree']},"
        f" with logs {st['with_logs']})",
        f"  stems without coordinate: {st['without_coordinate']}"
        f"   position source: {st['coordinate_source'] or 'none'}",
        f"  position quality: {s['position_quality']['rating']}"
        + (f"   ({note})" if (note := s["position_quality"]["boom_data_note"]) else ""),
        *_boom_lines(s["position_quality"]),
        f"  logs: {s['logs']['total']}   (units in file: diameter {s['units_in_file']['diameter']},"
        f" length {s['units_in_file']['length']}, volume {s['units_in_file']['volume']};"
        f" shown as mm / m / m3)",
        "  log volume per category (m3, categories are never added together):",
    ]
    for c in cats:
        lines.append(f"    {c:<18} {s['logs']['volume_m3_by_category'][c]:>10.4f}")
    est = s["felled_stem_estimates_m3_by_category"]
    if est:
        lines.append("  estimates of felled-only stems (no logs), m3:")
        for c, v in est.items():
            lines.append(f"    {c:<18} {v:>10.4f}")
    rows = s["by_species_and_product"]
    if rows:
        head = ["species", "product", "logs", *cats]
        table = [head] + [
            [r["species"], r["product"], str(r["logs"])]
            + [_cell(r["volume_m3_by_category"], c) for c in cats]
            for r in rows
        ]
        widths = [max(len(row[i]) for row in table) for i in range(len(head))]
        lines.append("  by species and product (volumes in m3, one column per category):")
        for i, row in enumerate(table):
            cells = [
                row[j].ljust(widths[j]) if j < 2 else row[j].rjust(widths[j])
                for j in range(len(head))
            ]
            lines.append("    " + "  ".join(cells))
            if i == 0:
                lines.append("    " + "  ".join("-" * w for w in widths))
    for w in s["warnings"]:
        lines.append(f"  warning: {w}")
    return "\n".join(lines)
