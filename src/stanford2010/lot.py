"""Lot manifest ``lot.json``: a neutral description of one harvest file for other systems.

The manifest is a data format, not an integration: it names the job, the machine, the period,
the species and the volumes (one figure per volume category, never added together), the
position quality, the harvest area if one was built, and the SHA-256 of the source file, so
that a receiving system can tie the figures to exactly that file. ``eudr_reference`` and
``eudr_verification`` are always written empty; they are filled outside this package.

The JSON schema is ``schemas/lot.schema.json`` in the repository.
"""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any

from . import __version__
from .model import HarvestReport
from .summary import summarize

LOT_FORMAT = "stanford2010-lot"
LOT_FORMAT_VERSION = "1.0"


def _sum_by_category(volume_dicts: list[dict[str, float]]) -> dict[str, float]:
    parts: dict[str, list[float]] = defaultdict(list)
    for volumes in volume_dicts:
        for category, value in volumes.items():
            parts[category].append(value)
    return {c: round(math.fsum(v), 6) for c, v in sorted(parts.items())}


def build_lot(
    report: HarvestReport,
    *,
    area_ha: float | None = None,
    area_geojson: str | None = None,
    anonymized: bool = False,
) -> dict[str, Any]:
    """The manifest as a JSON-serialisable dict.

    With ``anonymized`` the object names are left out (``null``): harvesting objects are often
    named after the forest owner.
    """
    summary = summarize(report)
    by_species: dict[str, list[dict[str, float]]] = defaultdict(list)
    stems_by_species: dict[str, int] = defaultdict(int)
    for stem in report.stems:
        name = stem.species_name or "?"
        stems_by_species[name] += 1
        by_species[name].extend(log.volumes_m3 for log in stem.logs)
    return {
        "lot_format": LOT_FORMAT,
        "lot_format_version": LOT_FORMAT_VERSION,
        "generator": f"stanford2010 {__version__}",
        "source": {
            "file": report.source,
            "sha256": report.source_sha256,
            "stanford_version": report.version,
            "file_created": summary["file_created"],
        },
        "objects": [
            {"key": o.key, "name": None if anonymized else o.name, "user_id": o.user_id}
            for o in report.objects
        ],
        "machine": summary["machine"],
        "period": {
            "first_felled": summary["period"]["first_felled"],
            "last_felled": summary["period"]["last_felled"],
        },
        "species": [
            {
                "name": name,
                "stems": stems_by_species[name],
                "log_volume_m3_by_category": _sum_by_category(by_species[name]),
            }
            for name in sorted(stems_by_species)
        ],
        "stems": summary["stems"]["total"],
        "logs": summary["logs"]["total"],
        "volume_m3": {
            "logs_by_category": summary["logs"]["volume_m3_by_category"],
            "felled_stem_estimates_by_category": summary["felled_stem_estimates_m3_by_category"],
        },
        "area_ha": area_ha,
        "area_geojson": area_geojson,
        "position_quality": summary["position_quality"],
        "anonymized": anonymized,
        "eudr_reference": None,
        "eudr_verification": None,
    }
