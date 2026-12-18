"""Spec 7 (a)-(d): each test must go red when the logic it guards is removed."""

from __future__ import annotations

import gzip
import json
import re
from pathlib import Path

import pytest

from conftest import DATA
from stanford2010 import (
    StanfordFormatError,
    StanfordUnitError,
    StanfordVersionError,
    StanfordXMLError,
    parse_hpr,
    read_hpr,
)
from stanford2010.export import to_geojson
from stanford2010.summary import summarize

XT = DATA / "HPR_V0303_MaxiXT_0116_20240424.hpr"
MTPS = DATA / "HPR_V0303_MaxiXplorer_031900_20200320_MTPS.hpr"
DEERE = DATA / "HPR_V0306_TimberMaticH_021015_20241119.hpr"


# (a) volume category must not be swapped or mixed ---------------------------------------
def test_a_volume_categories_not_swapped() -> None:
    # Independent values (tools/reference_counts.py): XT m3sob 7.7460, m3sub 6.9681.
    # Precondition: the two differ, so a swapped mapping can be detected.
    assert abs(7.7460 - 6.9681) > 0.1
    cat = summarize(read_hpr(XT))["logs"]["volume_m3_by_category"]
    assert cat["m3sob"] == pytest.approx(7.7460, abs=1e-6)
    assert cat["m3sub"] == pytest.approx(6.9681, abs=1e-6)


def test_a_estimated_volumes_kept_apart() -> None:
    # MTPS has 4 measured logs and 2 estimated ones: m3sob 0.6325 must not include
    # the 0.0310 of m3sobEstimated (reference: exact-category regex).
    cat = summarize(read_hpr(MTPS))["logs"]["volume_m3_by_category"]
    assert cat["m3sob"] == pytest.approx(0.6325, abs=1e-6)
    assert cat["m3sobEstimated"] == pytest.approx(0.0310, abs=1e-6)


# (b) coordinates removed -> counter rises, no crash --------------------------------------
def _strip_coordinates(raw: bytes, only_crane: bool = False) -> bytes:
    text = raw.decode("utf-8-sig")
    pattern = r"<StemCoordinates receiverPosition=\"%s[^>]*>.*?</StemCoordinates>\s*"
    label = "Crane tip" if only_crane else ""
    text = re.sub(pattern % label, "", text, flags=re.S)
    # Without the boom data as well: otherwise the crane tip is computed from it.
    return re.sub(r"<BoomPositioning .*?</BoomPositioning>\s*", "", text, flags=re.S).encode()


def test_b_no_coordinates_counts_and_does_not_crash() -> None:
    r = parse_hpr(_strip_coordinates(XT.read_bytes()), "x.hpr")
    summ = summarize(r)
    assert summ["stems"]["total"] == 59
    assert summ["stems"]["without_coordinate"] == 59
    gj = to_geojson(r)
    assert gj["features"] == [] and gj["stems_without_coordinate"] == 59


def test_b_without_crane_tip_falls_back_to_machine() -> None:
    r = parse_hpr(_strip_coordinates(XT.read_bytes(), only_crane=True), "x.hpr")
    summ = summarize(r)
    assert summ["stems"]["without_coordinate"] == 0
    assert summ["stems"]["coordinate_source"] == {"machine": 59}


# (c) wrong namespace / broken XML -> clear error -----------------------------------------
def test_c_wrong_namespace_is_a_clear_error() -> None:
    raw = XT.read_bytes().replace(b"urn:skogforsk:stanford2010", b"urn:example:other")
    with pytest.raises(StanfordFormatError, match="wrong XML namespace 'urn:example:other'"):
        parse_hpr(raw)


def test_c_broken_xml_is_a_clear_error() -> None:
    with pytest.raises(StanfordXMLError, match="not well-formed XML"):
        parse_hpr(XT.read_bytes()[:5000])


def test_c_unknown_version_and_wrong_message_type() -> None:
    raw = XT.read_bytes()
    with pytest.raises(StanfordVersionError, match=r"unsupported StanForD version '4\.0'"):
        parse_hpr(raw.replace(b'version="3.3"', b'version="4.0"'))
    with pytest.raises(StanfordFormatError, match="messageType is 'fpr'"):
        parse_hpr(raw.replace(b'messageType="hpr"', b'messageType="fpr"'))


def test_c_missing_unit_is_refused_not_guessed() -> None:
    raw = XT.read_bytes().replace(b' lengthUnit="cm"', b"")
    with pytest.raises(StanfordUnitError, match="lengthUnit"):
        parse_hpr(raw)


# (d) .hprz gives the same as .hpr --------------------------------------------------------
def test_d_hprz_equals_hpr(tmp_path: Path) -> None:
    z = tmp_path / "copy.hprz"
    z.write_bytes(gzip.compress(DEERE.read_bytes()))
    a, b = read_hpr(DEERE), read_hpr(z)
    assert b.stems == a.stems and len(a.stems) == 141
    assert b.products == a.products and b.species == a.species
    sa, sb = summarize(a), summarize(b)
    sa.pop("source"), sb.pop("source")
    assert sa == sb


def test_d_corrupt_gzip_is_a_clear_error(tmp_path: Path) -> None:
    z = tmp_path / "bad.hprz"
    z.write_bytes(gzip.compress(DEERE.read_bytes())[:200])
    with pytest.raises(StanfordXMLError, match="gzip"):
        read_hpr(z)


# GeoJSON: lon/lat order -------------------------------------------------------------------
def test_geojson_is_valid_and_lon_lat() -> None:
    gj = to_geojson(read_hpr(XT))
    assert gj["type"] == "FeatureCollection" and len(gj["features"]) == 59
    first = gj["features"][0]
    assert first["geometry"]["type"] == "Point"
    lon, lat = first["geometry"]["coordinates"]
    # Independent: first stem's crane tip in the raw file is lat 60.9090089225, lon 11.2346665036
    assert (lon, lat) == (11.2346665036, 60.9090089225)
    for f in gj["features"]:
        lo, la = f["geometry"]["coordinates"]
        assert -180 <= lo <= 180 and -90 <= la <= 90
        assert f["properties"]["coordinate_source"] == "crane_tip"
    json.dumps(gj)  # serialisable


def test_south_west_categories_give_negative_values() -> None:
    raw = XT.read_bytes().replace(b'latitudeCategory="North"', b'latitudeCategory="South"')
    raw = raw.replace(b'longitudeCategory="East"', b'longitudeCategory="West"')
    r = parse_hpr(raw)
    pos = r.stems[0].position
    assert pos is not None and pos.lat < 0 and pos.lon < 0


def test_unit_conversion_follows_header() -> None:
    base = read_hpr(XT).logs[0].length_m
    raw = XT.read_bytes().replace(b'lengthUnit="cm"', b'lengthUnit="m"')
    assert base is not None
    assert parse_hpr(raw).logs[0].length_m == pytest.approx(base * 100)
