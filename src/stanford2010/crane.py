"""Crane tip from machine position, machine bearing, boom angle and boom extension.

The StanForD 2010 schema (``BoomPositioningType``) fixes the meaning of the values:
``MachineBearing`` in degrees clockwise from north, ``BoomAngle`` in degrees clockwise from
``MachineBearing`` (0 = straight ahead, 90 = right), ``BoomExtension`` in centimetres. The
length unit of the file header does not apply to them.

The schema also allows ``BoomExtension`` to be a *default* value, and real files contain a
bearing that is always 0. A value that never changes within a file is therefore not treated
as a measurement, and no crane tip is computed from it. The same holds for the whole file if
any extension is longer than a harvester crane can be: one of the test files writes millimetres.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from .model import CRANE_TIP, CRANE_TIP_COMPUTED, MACHINE, BoomPosition, Coordinate, Stem

# WGS84 ellipsoid
_A = 6_378_137.0
_E2 = 0.006_694_379_990_14
#: Sanity limit, well above the reach of harvester cranes (about 10 to 15 m).
MAX_EXTENSION_M = 20.0


@dataclass(frozen=True, slots=True)
class BoomCheck:
    """Can the boom data of a file be used to compute crane tips?"""

    stems_with_data: int
    bearing_varies: bool
    extension_varies: bool
    extension_plausible: bool

    @property
    def usable(self) -> bool:
        return self.bearing_varies and self.extension_varies and self.extension_plausible

    @property
    def reason(self) -> str | None:
        """Why the data is not used (``None`` if it is usable)."""
        if self.stems_with_data == 0:
            return "no complete boom data (angle, extension, machine bearing)"
        if not self.extension_plausible:
            return f"boom extension over {MAX_EXTENSION_M:g} m (not in centimetres?)"
        constant = [
            name
            for name, varies in (
                ("machine bearing", self.bearing_varies),
                ("boom extension", self.extension_varies),
            )
            if not varies
        ]
        if not constant:
            return None
        return f"{' and '.join(constant)} never changes in this file (default value?)"


def check_boom(stems: Sequence[Stem]) -> BoomCheck:
    """Look at all stems of one file: do bearing and extension vary at all?"""
    booms = [s.boom for s in stems if s.boom is not None]
    return BoomCheck(
        stems_with_data=len(booms),
        bearing_varies=len({b.machine_bearing_deg for b in booms}) > 1,
        extension_varies=len({b.extension_m for b in booms}) > 1,
        extension_plausible=all(b.extension_m <= MAX_EXTENSION_M for b in booms),
    )


def crane_tip(machine: Coordinate, boom: BoomPosition) -> Coordinate:
    """Position ``boom.extension_m`` away from the machine in the direction of the boom.

    Uses the local radii of curvature of the WGS84 ellipsoid: over the length of a crane the
    error is far below a millimetre, and the bearing stays relative to true north (in a UTM
    grid it would have to be corrected for the meridian convergence).
    """
    heading = math.radians(boom.machine_bearing_deg + boom.angle_deg)
    north = boom.extension_m * math.cos(heading)
    east = boom.extension_m * math.sin(heading)
    lat = math.radians(machine.lat)
    w = 1.0 - _E2 * math.sin(lat) ** 2
    meridian = _A * (1.0 - _E2) / w**1.5
    prime_vertical = _A / math.sqrt(w)
    return Coordinate(
        lat=round(machine.lat + math.degrees(north / meridian), 8),
        lon=round(machine.lon + math.degrees(east / (prime_vertical * math.cos(lat))), 8),
        altitude_m=None,
        source=CRANE_TIP_COMPUTED,
    )


def add_computed_tips(stems: Sequence[Stem]) -> None:
    """Add a computed tip to stems without a reported one, if the file's data allows it."""
    if not check_boom(stems).usable:
        return
    for stem in stems:
        machine = stem.coordinates.get(MACHINE)
        if stem.boom is None or machine is None or CRANE_TIP in stem.coordinates:
            continue
        stem.coordinates[CRANE_TIP_COMPUTED] = crane_tip(machine, stem.boom)
