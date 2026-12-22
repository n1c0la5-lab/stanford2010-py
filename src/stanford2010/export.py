"""Writers: GeoJSON (lon/lat order), CSV, JSON, lot manifest, anonymized copy."""

from __future__ import annotations

import csv
import io
import json
import re
from pathlib import Path
from typing import Any

from .anonymize import anonymize_document
from .errors import StanfordError
from .lot import build_lot
from .model import CRANE_TIP, CRANE_TIP_COMPUTED, MACHINE, HarvestReport, Stem
from .reader import document_bytes
from .summary import summarize

_COLORS = {CRANE_TIP: "#2e7d32", CRANE_TIP_COMPUTED: "#9e9d24", MACHINE: "#1565c0"}


def _slug(text: str) -> str:
    return re.sub(r"[^0-9A-Za-z]+", "_", text).strip("_").lower()


def _stem_log_volumes(stem: Stem) -> dict[str, float]:
    out: dict[str, float] = {}
    for log in stem.logs:
        for cat, val in log.volumes_m3.items():
            out[cat] = out.get(cat, 0.0) + val
    return {c: round(v, 6) for c, v in out.items()}


def to_geojson(report: HarvestReport) -> dict[str, Any]:
    """FeatureCollection of stems with a usable position. Coordinates are [lon, lat].

    Stems without a position cannot be drawn; their number is stated in the
    collection (``stems_without_coordinate``) and they remain in ``stems.csv``.
    """
    features: list[dict[str, Any]] = []
    without = 0
    for stem in report.stems:
        pos = stem.position
        if pos is None:
            without += 1
            continue
        features.append(
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [pos.lon, pos.lat]},
                "properties": {
                    "stem_key": stem.key,
                    "stem_number": stem.number,
                    "species": stem.species_name,
                    "felled_at": stem.felled_at.isoformat() if stem.felled_at else None,
                    "processing": stem.processing_category,
                    "multi_tree": stem.multi_tree,
                    "dbh_mm": stem.dbh_mm,
                    "coordinate_source": pos.source,
                    "altitude_m": pos.altitude_m,
                    "logs": len(stem.logs),
                    "log_volume_m3": _stem_log_volumes(stem),
                    "marker-color": _COLORS.get(pos.source, "#757575"),
                },
            }
        )
    return {
        "type": "FeatureCollection",
        "source": report.source,
        "stems_total": len(report.stems),
        "stems_without_coordinate": without,
        "features": features,
    }


def _fmt(value: object) -> object:
    return "" if value is None else value


def stems_rows(report: HarvestReport) -> tuple[list[str], list[dict[str, object]]]:
    log_cats = sorted({c for s in report.stems for c in _stem_log_volumes(s)})
    stem_cats = sorted({c for s in report.stems for c in s.stem_volumes_m3})
    cols = [
        "stem_key", "stem_number", "species", "species_key", "felled_at", "processing",
        "multi_tree", "dbh_mm", "lat", "lon", "altitude_m", "coordinate_source",
        "crane_tip_lat", "crane_tip_lon", "machine_lat", "machine_lon", "logs",
        *[f"log_volume_{_slug(c)}_m3" for c in log_cats],
        *[f"stem_volume_{_slug(c)}_m3" for c in stem_cats],
    ]  # fmt: skip
    rows: list[dict[str, object]] = []
    for s in report.stems:
        pos = s.position
        crane, mach = s.coordinates.get(CRANE_TIP), s.coordinates.get(MACHINE)
        row: dict[str, object] = {
            "stem_key": s.key, "stem_number": s.number, "species": s.species_name,
            "species_key": s.species_key,
            "felled_at": s.felled_at.isoformat() if s.felled_at else None,
            "processing": s.processing_category, "multi_tree": s.multi_tree, "dbh_mm": s.dbh_mm,
            "lat": pos.lat if pos else None, "lon": pos.lon if pos else None,
            "altitude_m": pos.altitude_m if pos else None,
            "coordinate_source": pos.source if pos else None,
            "crane_tip_lat": crane.lat if crane else None,
            "crane_tip_lon": crane.lon if crane else None,
            "machine_lat": mach.lat if mach else None,
            "machine_lon": mach.lon if mach else None,
            "logs": len(s.logs),
        }  # fmt: skip
        lv = _stem_log_volumes(s)
        for c in log_cats:
            row[f"log_volume_{_slug(c)}_m3"] = lv.get(c)
        for c in stem_cats:
            row[f"stem_volume_{_slug(c)}_m3"] = s.stem_volumes_m3.get(c)
        rows.append(row)
    return cols, rows


def logs_rows(report: HarvestReport) -> tuple[list[str], list[dict[str, object]]]:
    vol_cats = sorted({c for log in report.logs for c in log.volumes_m3})
    dia_cats = sorted({c for log in report.logs for c in log.diameters_mm})
    cols = [
        "stem_key", "log_key", "species", "product_key", "product", "length_m",
        *[f"diameter_{_slug(c)}_mm" for c in dia_cats],
        *[f"volume_{_slug(c)}_m3" for c in vol_cats],
    ]  # fmt: skip
    rows: list[dict[str, object]] = []
    for log in report.logs:
        row: dict[str, object] = {
            "stem_key": log.stem_key, "log_key": log.key, "species": log.species_name,
            "product_key": log.product_key, "product": log.product_name,
            "length_m": log.length_m,
        }  # fmt: skip
        for c in dia_cats:
            row[f"diameter_{_slug(c)}_mm"] = log.diameters_mm.get(c)
        for c in vol_cats:
            row[f"volume_{_slug(c)}_m3"] = log.volumes_m3.get(c)
        rows.append(row)
    return cols, rows


def _csv_text(cols: list[str], rows: list[dict[str, object]]) -> str:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=cols)
    writer.writeheader()
    for row in rows:
        writer.writerow({k: _fmt(v) for k, v in row.items()})
    return buffer.getvalue()


def export_report(
    report: HarvestReport,
    out: Path,
    *,
    source: bytes | None = None,
    anonymize: bool = False,
    with_area: bool = False,
) -> list[Path]:
    """Write stems.geojson, stems.csv, logs.csv, summary.json and lot.json into ``out``.

    ``with_area`` also writes ``area.geojson`` (default radii; needs the ``[area]`` extra) and
    puts its size into ``lot.json``. ``anonymize`` needs the raw ``source`` bytes: it writes
    ``anonymized.hpr`` (contact fields and object names masked, see ``anonymize.py``) and leaves
    the object names out of ``lot.json``. The other files never contain contact fields.
    Everything is prepared in memory first; if a step fails, nothing is written.
    """
    if anonymize and source is None:
        raise StanfordError("anonymize needs the bytes of the source file")
    files: dict[str, str | bytes] = {
        "stems.geojson": json.dumps(to_geojson(report), indent=1, ensure_ascii=False) + "\n",
        "stems.csv": _csv_text(*stems_rows(report)),
        "logs.csv": _csv_text(*logs_rows(report)),
        "summary.json": json.dumps(summarize(report), indent=2, ensure_ascii=False) + "\n",
    }
    area_ha: float | None = None
    if with_area:
        from .area import build_area, dumps_geojson, positions_of, require_area_extra

        require_area_extra()
        area = build_area(positions_of([report]))
        files["area.geojson"] = dumps_geojson(area.geojson) + "\n"
        area_ha = area.area_ha
    if anonymize:
        assert source is not None
        files["anonymized.hpr"] = anonymize_document(document_bytes(source))
    lot = build_lot(
        report,
        area_ha=area_ha,
        area_geojson="area.geojson" if with_area else None,
        anonymized=anonymize,
    )
    files["lot.json"] = json.dumps(lot, indent=2, ensure_ascii=False) + "\n"

    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, content in files.items():
        path = out / name
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, "utf-8", newline="")
        paths.append(path)
    return paths
