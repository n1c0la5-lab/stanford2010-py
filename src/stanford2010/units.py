"""Unit handling. Units always come from the file header; nothing is assumed.

Values are normalised on reading: diameters to millimetres, lengths to metres,
volumes to cubic metres. The original header units stay available in
``HarvestReport.units``.
"""

from __future__ import annotations

from .errors import StanfordUnitError

_DIAMETER_TO_MM = {"mm": 1.0, "cm": 10.0, "dm": 100.0, "m": 1000.0, "in": 25.4, "inch": 25.4}
_LENGTH_TO_M = {
    "mm": 0.001,
    "cm": 0.01,
    "dm": 0.1,
    "m": 1.0,
    "in": 0.0254,
    "inch": 0.0254,
    "ft": 0.3048,
    "feet": 0.3048,
}
_VOLUME_TO_M3 = {"m3": 1.0, "dm3": 0.001, "l": 0.001, "ft3": 0.028316846592}


def _factor(table: dict[str, float], attribute: str, unit: str | None) -> float:
    if unit is None:
        raise StanfordUnitError(
            f"header attribute '{attribute}' is missing; refusing to guess the unit"
        )
    try:
        return table[unit.strip().lower()]
    except KeyError:
        known = ", ".join(sorted(table))
        raise StanfordUnitError(f"unsupported {attribute}='{unit}' (supported: {known})") from None


def diameter_factor(unit: str | None) -> float:
    """Factor converting a diameter in ``unit`` (``diameterUnit``) to millimetres."""
    return _factor(_DIAMETER_TO_MM, "diameterUnit", unit)


def length_factor(unit: str | None) -> float:
    """Factor converting a length in ``unit`` (``lengthUnit``) to metres."""
    return _factor(_LENGTH_TO_M, "lengthUnit", unit)


def volume_factor(unit: str | None) -> float:
    """Factor converting a volume in ``unit`` (``volumeUnit``) to cubic metres."""
    return _factor(_VOLUME_TO_M3, "volumeUnit", unit)
