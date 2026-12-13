"""Plain dataclasses describing a harvest report.

Volume categories (``m3sob``, ``m3sub``, ``m3sobEstimated`` ...) are never merged:
every volume is a ``{category: cubic metres}`` mapping.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

CRANE_TIP = "crane_tip"
MACHINE = "machine"
#: Order of preference when choosing the position of a stem.
PREFERRED_SOURCES = (CRANE_TIP, MACHINE)


@dataclass(frozen=True, slots=True)
class Units:
    """Unit attributes of the file header, verbatim (``None`` if absent)."""

    diameter: str | None
    length: str | None
    volume: str | None
    area: str | None
    weight: str | None


@dataclass(frozen=True, slots=True)
class Machine:
    category: str | None
    manufacturer: str | None
    model: str | None
    head_manufacturer: str | None
    head_model: str | None


@dataclass(frozen=True, slots=True)
class SpeciesGroup:
    key: str
    name: str


@dataclass(frozen=True, slots=True)
class Product:
    """A product (assortment) definition. Names are not unique; keys are."""

    key: str
    name: str
    classified: bool


@dataclass(frozen=True, slots=True)
class Coordinate:
    """WGS84 position. ``source`` is ``crane_tip``, ``machine`` or the raw receiver label."""

    lat: float
    lon: float
    altitude_m: float | None
    source: str


@dataclass(frozen=True, slots=True)
class Log:
    """One log (section). Diameters in mm, length in m, volumes in m3 by category."""

    stem_key: str
    key: str | None
    product_key: str | None
    product_name: str | None
    species_name: str | None
    length_m: float | None
    diameters_mm: dict[str, float]
    volumes_m3: dict[str, float]


@dataclass(slots=True)
class Stem:
    key: str
    number: str | None
    species_key: str | None
    species_name: str | None
    felled_at: datetime | None
    processing_category: str | None
    multi_tree: bool | None
    dbh_mm: float | None
    #: All usable positions by source (``crane_tip``, ``machine``, ...).
    coordinates: dict[str, Coordinate]
    logs: list[Log] = field(default_factory=list)
    #: Stem-level volumes (felled-only stems carry estimates here), m3 by category.
    stem_volumes_m3: dict[str, float] = field(default_factory=dict)

    @property
    def position(self) -> Coordinate | None:
        """Crane tip if present, else machine position, else ``None`` (never anything else)."""
        for source in PREFERRED_SOURCES:
            if source in self.coordinates:
                return self.coordinates[source]
        return None


@dataclass(slots=True)
class HarvestReport:
    source: str
    version: str
    units: Units
    machine: Machine
    created: datetime | None
    species: dict[str, SpeciesGroup]
    products: dict[str, Product]
    stems: list[Stem]
    warnings: list[str] = field(default_factory=list)

    @property
    def logs(self) -> list[Log]:
        return [log for stem in self.stems for log in stem.logs]
