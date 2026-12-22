"""Crane tip from machine position, machine bearing, boom angle and boom extension.

The StanForD 2010 schema (``BoomPositioningType``) fixes the meaning of the values:
``MachineBearing`` in degrees clockwise from north, ``BoomAngle`` in degrees clockwise from
``MachineBearing`` (0 = straight ahead, 90 = right), ``BoomExtension`` in centimetres. The
length unit of the file header does not apply to them.

The schema also allows ``BoomExtension`` to be a *default* value, and real files contain a
bearing that is always 0. A value that never changes within a file is therefore not treated
as a measurement, and no crane tip is computed from it. The same holds for the whole file if
any extension is longer than a harvester crane can be: one of the test files writes millimetres.

Plausibility rules from Skogforsk (communication, December 2026), applied per file:

* ``BoomAngle``: more than :data:`MAX_ZERO_ANGLE_SHARE` of the angles exactly 0 means a sensor
  problem; the angles of the whole file are discarded.
* ``BoomExtension``: a value that is (nearly) the same for every stem is a placeholder, not a
  measurement (constant: discarded; very small spread: warning, see
  :data:`MIN_EXTENSION_SPREAD_M`).
* The unit of ``BoomExtension`` is an *assumption* (:data:`EXTENSION_UNIT_ASSUMED`) and is
  reported as such in the summary.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction

from .model import CRANE_TIP, CRANE_TIP_COMPUTED, MACHINE, BoomPosition, Coordinate, Stem

# WGS84 ellipsoid
_A = 6_378_137.0
_E2 = 0.006_694_379_990_14
#: Sanity limit, well above the reach of harvester cranes (about 10 to 15 m).
MAX_EXTENSION_M = 20.0
#: More than this share of ``BoomAngle`` values exactly 0 makes the angles of the whole file
#: unusable (known sensor problem). Source: Skogforsk (communication, December 2026).
#: Exactly 5 % is still accepted ("more than 5 %").
MAX_ZERO_ANGLE_SHARE = Fraction(5, 100)
#: A boom extension whose standard deviation over all stems of a file is below this value
#: (but not zero) is reported as a possible placeholder; the tips are still computed.
#: Why 1.0 m: in the seven test files the extension is either constant (standard deviation 0)
#: or clearly spread; the only file with measured extensions in centimetres
#: (``HPR_V0303_MaxiXT_0116``, 58 stems) has a standard deviation of 1.10 m. Its computed tips
#: lie 0.98 m (95th percentile) from the reported tips (``tests/test_crane.py``). A spread of
#: the extension below that error carries less information than the method's own error,
#: so the extension may well be a placeholder. The test files contain no case between 0 and
#: 1.10 m; the value is a reasoned limit, not a calibrated one.
MIN_EXTENSION_SPREAD_M = 1.0
#: Unit in which ``BoomExtension`` is read. ASSUMPTION: the StanForD 2010 schema documents
#: centimetres; it is not confirmed for every manufacturer (one John Deere test file writes
#: values that only make sense as millimetres and is refused by ``MAX_EXTENSION_M``).
EXTENSION_UNIT_ASSUMED = "cm"


@dataclass(frozen=True, slots=True)
class BoomCheck:
    """Can the boom data of a file be used to compute crane tips?"""

    stems_with_data: int
    bearing_varies: bool
    extension_varies: bool
    extension_plausible: bool
    #: Number of stems whose ``BoomAngle`` is exactly 0.
    zero_angles: int = 0
    #: Population standard deviation of the extension in metres (``None`` without data).
    extension_spread_m: float | None = None

    @property
    def zero_angle_share(self) -> Fraction:
        if self.stems_with_data == 0:
            return Fraction(0)
        return Fraction(self.zero_angles, self.stems_with_data)

    @property
    def angle_plausible(self) -> bool:
        return self.zero_angle_share <= MAX_ZERO_ANGLE_SHARE

    @property
    def usable(self) -> bool:
        return (
            self.bearing_varies
            and self.extension_varies
            and self.extension_plausible
            and self.angle_plausible
        )

    @property
    def reasons(self) -> list[str]:
        """Every reason why the data is not used, in plain words (empty if usable)."""
        if self.stems_with_data == 0:
            return ["no complete boom data (angle, extension, machine bearing)"]
        out: list[str] = []
        if not self.angle_plausible:
            out.append(
                f"BoomAngle discarded: {_percent(self.zero_angle_share)} zero values "
                f"(threshold {_percent(MAX_ZERO_ANGLE_SHARE)})"
            )
        if not self.extension_plausible:
            out.append(f"boom extension over {MAX_EXTENSION_M:g} m (not in centimetres?)")
        constant = [
            name
            for name, varies in (
                ("machine bearing", self.bearing_varies),
                ("boom extension", self.extension_varies),
            )
            if not varies
        ]
        if constant:
            out.append(f"{' and '.join(constant)} never changes in this file (default value?)")
        return out

    @property
    def reason(self) -> str | None:
        """Why the data is not used (``None`` if it is usable); all reasons joined."""
        return "; ".join(self.reasons) or None

    @property
    def warnings(self) -> list[str]:
        """Doubts that do not stop the computation."""
        spread = self.extension_spread_m
        if self.extension_varies and spread is not None and spread < MIN_EXTENSION_SPREAD_M:
            return [
                f"BoomExtension varies very little: standard deviation {spread:.2f} m "
                f"(warning below {MIN_EXTENSION_SPREAD_M:g} m; placeholder value?)"
            ]
        return []


def _percent(share: Fraction) -> str:
    return f"{float(share) * 100:.3g} %"


def check_boom(stems: Sequence[Stem]) -> BoomCheck:
    """Look at all stems of one file: do the boom values look like measurements?"""
    booms = [s.boom for s in stems if s.boom is not None]
    extensions = [b.extension_m for b in booms]
    return BoomCheck(
        stems_with_data=len(booms),
        bearing_varies=len({b.machine_bearing_deg for b in booms}) > 1,
        extension_varies=len(set(extensions)) > 1,
        extension_plausible=all(e <= MAX_EXTENSION_M for e in extensions),
        zero_angles=sum(1 for b in booms if b.angle_deg == 0),
        extension_spread_m=round(statistics.pstdev(extensions), 4) if extensions else None,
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
