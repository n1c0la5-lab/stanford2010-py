"""Reader for StanForD 2010 ``hpr`` files (plain XML or gzip-compressed ``.hprz``)."""

from __future__ import annotations

import gzip
import hashlib
import io
import xml.etree.ElementTree as ET
import zlib
from collections import Counter
from datetime import datetime
from pathlib import Path

from .crane import EXTENSION_UNIT_ASSUMED, add_computed_tips
from .errors import StanfordFormatError, StanfordVersionError, StanfordXMLError
from .model import (
    CRANE_TIP,
    MACHINE,
    BoomPosition,
    Coordinate,
    HarvestObject,
    HarvestReport,
    Log,
    Machine,
    Product,
    SpeciesGroup,
    Stem,
    Units,
)
from .units import diameter_factor, length_factor, volume_factor

NAMESPACE = "urn:skogforsk:stanford2010"
SUPPORTED_MAJOR_VERSIONS = (2, 3)
#: Upper bound for decompressed ``.hprz`` content (guards against decompression bombs).
MAX_DECOMPRESSED_BYTES = 512 * 1024 * 1024

_NS = f"{{{NAMESPACE}}}"
_STEM_KINDS = (
    "SingleTreeProcessedStem",
    "MultiTreeProcessedStem",
    "SingleTreeFelledStem",
    "MultiTreeFelledStem",
)
#: Receiver labels we know. Anything else is kept under its raw label but never preferred.
_RECEIVER_SOURCES = {
    "crane tip position when felling the tree": CRANE_TIP,
    "base machine position": MACHINE,
}
_GZIP_MAGIC = b"\x1f\x8b"


class _Warnings:
    """Collects warnings, folding repeats into one line with a count."""

    def __init__(self) -> None:
        self._counts: Counter[str] = Counter()

    def add(self, message: str) -> None:
        self._counts[message] += 1

    def as_list(self) -> list[str]:
        return [m if n == 1 else f"{m} ({n}x)" for m, n in self._counts.items()]


def read_hpr(path: str | Path) -> HarvestReport:
    """Read an ``.hpr`` or ``.hprz`` file. Compression is detected by content, not extension."""
    p = Path(path)
    return parse_hpr(read_file(p), source=p.name)


def read_file(path: Path) -> bytes:
    """The raw bytes of a file, with a clear error if it cannot be read."""
    try:
        return path.read_bytes()
    except OSError as exc:
        raise StanfordXMLError(f"cannot read file: {exc.strerror or exc}") from exc


def parse_hpr(data: bytes, source: str = "<memory>") -> HarvestReport:
    """Parse the bytes of an ``hpr`` document (gzip is unpacked transparently)."""
    digest = hashlib.sha256(data).hexdigest()
    root = _parse(document_bytes(data))
    report = _build(root, source)
    report.source_sha256 = digest
    return report


def document_bytes(data: bytes) -> bytes:
    """The XML document: ``data`` itself, or its content if it is gzip-compressed."""
    return _gunzip(data) if data[:2] == _GZIP_MAGIC else data


def _parse(data: bytes) -> ET.Element:
    try:
        return ET.fromstring(data)
    except ET.ParseError as exc:
        raise StanfordXMLError(f"not well-formed XML: {exc}") from exc


def _gunzip(data: bytes) -> bytes:
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as fh:
            out = fh.read(MAX_DECOMPRESSED_BYTES + 1)
    except (OSError, EOFError, zlib.error) as exc:
        raise StanfordXMLError(f"corrupt gzip data: {exc}") from exc
    if len(out) > MAX_DECOMPRESSED_BYTES:
        raise StanfordXMLError(
            f"decompressed content exceeds {MAX_DECOMPRESSED_BYTES // (1024 * 1024)} MiB; refusing"
        )
    return out


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _text(parent: ET.Element | None, name: str) -> str | None:
    if parent is None:
        return None
    child = parent.find(f"{_NS}{name}")
    if child is None or child.text is None:
        return None
    value = child.text.strip()
    return value or None


def _parse_time(text: str | None, warn: _Warnings) -> datetime | None:
    if text is None:
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        warn.add("unparseable timestamp ignored")
        return None


def _number(text: str | None, what: str, warn: _Warnings) -> float | None:
    if text is None:
        return None
    try:
        return float(text)
    except ValueError:
        warn.add(f"non-numeric {what} ignored")
        return None


def _put(
    target: dict[str, float], key: str, value: float, qualifier: str | None, warn: _Warnings
) -> None:
    """Store ``value`` under ``key``; a duplicate is kept under a qualified name, not dropped."""
    if key in target:
        key = f"{key} [{qualifier or 'duplicate'}]"
        warn.add("duplicate category within one element kept under a qualified name")
    target[key] = value


def _check_root(root: ET.Element) -> None:
    if root.tag == f"{_NS}HarvestedProduction":
        return
    if _local(root.tag) == "HarvestedProduction":
        found = root.tag[1:].split("}")[0] if root.tag.startswith("{") else "(none)"
        raise StanfordFormatError(
            f"wrong XML namespace '{found}'; expected '{NAMESPACE}' (StanForD 2010)"
        )
    raise StanfordFormatError(
        f"root element is <{_local(root.tag)}>, expected <HarvestedProduction> "
        f"in namespace '{NAMESPACE}'"
    )


def _check_version(root: ET.Element) -> str:
    version = root.get("version")
    if version is None:
        raise StanfordVersionError("attribute 'version' missing on <HarvestedProduction>")
    try:
        major = int(version.split(".")[0])
    except ValueError:
        raise StanfordVersionError(f"unreadable StanForD version '{version}'") from None
    if major not in SUPPORTED_MAJOR_VERSIONS:
        supported = ", ".join(f"{m}.x" for m in SUPPORTED_MAJOR_VERSIONS)
        raise StanfordVersionError(
            f"unsupported StanForD version '{version}' (supported: {supported})"
        )
    return version


def _build(root: ET.Element, source: str) -> HarvestReport:
    _check_root(root)
    message_type = root.get("messageType")
    if message_type is not None and message_type != "hpr":
        hint = " (forwarder files are not supported yet)" if message_type == "fpr" else ""
        raise StanfordFormatError(f"messageType is '{message_type}', expected 'hpr'{hint}")
    version = _check_version(root)
    warn = _Warnings()
    if message_type is None:
        warn.add("attribute 'messageType' missing; treated as hpr")

    units = Units(
        diameter=root.get("diameterUnit"),
        length=root.get("lengthUnit"),
        volume=root.get("volumeUnit"),
        area=root.get("areaUnit"),
        weight=root.get("weightUnit"),
    )

    machine_el = root.find(f"{_NS}Machine")
    if machine_el is None:
        warn.add("no <Machine> element found")
    machine = Machine(
        category=machine_el.get("machineCategory") if machine_el is not None else None,
        manufacturer=_text(machine_el, "MachineBaseManufacturer"),
        model=_text(machine_el, "MachineBaseModel"),
        head_manufacturer=_text(machine_el, "MachineHeadManufacturer"),
        head_model=_text(machine_el, "MachineHeadModel"),
    )
    created = _parse_time(_text(root.find(f"{_NS}HarvestedProductionHeader"), "CreationDate"), warn)

    objects = [
        HarvestObject(
            key=_text(el, "ObjectKey"),
            name=_text(el, "ObjectName"),
            user_id=_text(el, "ObjectUserID"),
        )
        for el in root.iter(f"{_NS}ObjectDefinition")
    ]

    species: dict[str, SpeciesGroup] = {}
    for el in root.iter(f"{_NS}SpeciesGroupDefinition"):
        key, name = _text(el, "SpeciesGroupKey"), _text(el, "SpeciesGroupName")
        if key is None:
            warn.add("SpeciesGroupDefinition without key ignored")
            continue
        species[key] = SpeciesGroup(key=key, name=name or key)

    products: dict[str, Product] = {}
    for el in root.iter(f"{_NS}ProductDefinition"):
        key = _text(el, "ProductKey")
        if key is None:
            warn.add("ProductDefinition without key ignored")
            continue
        name_el = next(el.iter(f"{_NS}ProductName"), None)
        name = (name_el.text or "").strip() if name_el is not None else ""
        products[key] = Product(
            key=key,
            name=name or key,
            classified=el.find(f"{_NS}ClassifiedProductDefinition") is not None,
        )

    # A unit attribute is only demanded when a value that needs it actually occurs.
    d_factor = diameter_factor(units.diameter) if _occurs(root, "DBH", "LogDiameter") else 1.0
    l_factor = length_factor(units.length) if _occurs(root, "LogLength") else 1.0
    v_factor = volume_factor(units.volume) if _occurs(root, "LogVolume", "StemVolume") else 1.0

    stems = [
        _stem(el, species, products, d_factor, l_factor, v_factor, warn)
        for el in root.iter(f"{_NS}Stem")
    ]
    add_computed_tips(stems)
    if not stems:
        warn.add("file contains no <Stem> elements")

    return HarvestReport(
        source=source,
        version=version,
        units=units,
        machine=machine,
        created=created,
        species=species,
        products=products,
        stems=stems,
        warnings=warn.as_list(),
        objects=objects,
    )


def _occurs(root: ET.Element, *names: str) -> bool:
    return any(next(root.iter(f"{_NS}{n}"), None) is not None for n in names)


def _coordinate(el: ET.Element, warn: _Warnings) -> Coordinate | None:
    label = el.get("receiverPosition", "").strip()
    source = _RECEIVER_SOURCES.get(label.lower(), label or "unknown")
    crs = el.get("coordinateReferenceSystem")
    if crs != "WGS84":
        warn.add(f"position with coordinate reference system '{crs}' not used (only WGS84)")
        return None
    lat_el, lon_el = el.find(f"{_NS}Latitude"), el.find(f"{_NS}Longitude")
    if lat_el is None or lon_el is None:
        warn.add("position without latitude/longitude not used")
        return None
    lat = _number(lat_el.text, "latitude", warn)
    lon = _number(lon_el.text, "longitude", warn)
    if lat is None or lon is None:
        warn.add("position without usable latitude/longitude not used")
        return None
    if lat_el.get("latitudeCategory") == "South":
        lat = -abs(lat)
    if lon_el.get("longitudeCategory") == "West":
        lon = -abs(lon)
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        warn.add("position outside the valid lat/lon range not used")
        return None
    alt = _number(_text(el, "Altitude"), "altitude", warn)
    return Coordinate(lat=lat, lon=lon, altitude_m=alt, source=source)


def _boom(el: ET.Element, warn: _Warnings) -> BoomPosition | None:
    """Boom data at felling. Angles in degrees (schema); the extension unit is an ASSUMPTION.

    The extension is read in ``EXTENSION_UNIT_ASSUMED`` (centimetres, as the schema documents),
    see ``crane.py``.
    """
    for b in el.findall(f"{_NS}BoomPositioning"):
        if b.get("boomPositioningCategory") != "Felling":
            continue
        angle = _number(_text(b, "BoomAngle"), "boom angle", warn)
        extension = _number(_text(b, "BoomExtension"), "boom extension", warn)
        bearing = _number(_text(b, "MachineBearing"), "machine bearing", warn)
        if angle is None or extension is None or bearing is None:
            return None
        if not (0 <= angle <= 360 and 0 <= bearing <= 360 and extension > 0):
            warn.add("boom data out of range not used")
            return None
        return BoomPosition(angle, extension * length_factor(EXTENSION_UNIT_ASSUMED), bearing)
    return None


def _stem(
    el: ET.Element,
    species: dict[str, SpeciesGroup],
    products: dict[str, Product],
    d_factor: float,
    l_factor: float,
    v_factor: float,
    warn: _Warnings,
) -> Stem:
    key = _text(el, "StemKey")
    if key is None:
        warn.add("stem without <StemKey>")
        key = ""
    species_key = _text(el, "SpeciesGroupKey")
    species_name = None
    if species_key is not None:
        group = species.get(species_key)
        if group is None:
            warn.add("stem refers to a species group that is not defined")
        else:
            species_name = group.name

    kind = next((c for c in el if _local(c.tag) in _STEM_KINDS), None)
    processing = _text(el, "ProcessingCategory")
    multi: bool | None
    if kind is not None:
        multi = _local(kind.tag).startswith("MultiTree")
    elif processing is not None:
        multi = processing.startswith("MultiTree")
    else:
        multi = None
    if kind is None:
        warn.add("stem without a recognised stem-data element (no DBH, no logs)")

    felled_at = _parse_time(
        _text(el, "HarvestDate") or _text(el.find(f"{_NS}Extension"), "FellCutStartTime"), warn
    )

    coordinates: dict[str, Coordinate] = {}
    for c_el in el.findall(f"{_NS}StemCoordinates"):
        coord = _coordinate(c_el, warn)
        if coord is not None:
            coordinates.setdefault(coord.source, coord)

    dbh = _number(_text(kind, "DBH"), "DBH", warn)
    stem = Stem(
        key=key,
        number=_text(el, "StemNumber"),
        species_key=species_key,
        species_name=species_name,
        felled_at=felled_at,
        processing_category=processing,
        multi_tree=multi,
        dbh_mm=dbh * d_factor if dbh is not None else None,
        coordinates=coordinates,
        boom=_boom(el, warn),
    )
    if kind is None:
        return stem

    for sv in kind.findall(f"{_NS}StemVolume"):
        value = _number(sv.text, "stem volume", warn)
        if value is not None:
            category = sv.get("stemVolumeCategory", "unspecified")
            _put(stem.stem_volumes_m3, category, value * v_factor, None, warn)

    for log_el in kind.findall(f"{_NS}Log"):
        stem.logs.append(
            _log(log_el, key, species_name, products, d_factor, l_factor, v_factor, warn)
        )
    return stem


def _log(
    el: ET.Element,
    stem_key: str,
    species_name: str | None,
    products: dict[str, Product],
    d_factor: float,
    l_factor: float,
    v_factor: float,
    warn: _Warnings,
) -> Log:
    product_key = _text(el, "ProductKey")
    product_name = None
    if product_key is not None:
        product = products.get(product_key)
        if product is None:
            warn.add("log refers to a product that is not defined")
        else:
            product_name = product.name

    volumes: dict[str, float] = {}
    for v in el.findall(f"{_NS}LogVolume"):
        value = _number(v.text, "log volume", warn)
        if value is not None:
            category = v.get("logVolumeCategory", "unspecified")
            _put(volumes, category, value * v_factor, v.get("logMeasurementCategory"), warn)

    diameters: dict[str, float] = {}
    length: float | None = None
    for m in el.findall(f"{_NS}LogMeasurement"):
        qualifier = m.get("logMeasurementCategory")
        for d in m.findall(f"{_NS}LogDiameter"):
            value = _number(d.text, "log diameter", warn)
            if value is not None:
                category = d.get("logDiameterCategory", "unspecified")
                _put(diameters, category, value * d_factor, qualifier, warn)
        if length is None:
            raw = _number(_text(m, "LogLength"), "log length", warn)
            if raw is not None:
                length = raw * l_factor

    return Log(
        stem_key=stem_key,
        key=_text(el, "LogKey"),
        product_key=product_key,
        product_name=product_name,
        species_name=species_name,
        length_m=length,
        diameters_mm=diameters,
        volumes_m3=volumes,
    )
