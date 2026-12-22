# stanford2010-py

[![CI](https://github.com/n1c0la5-lab/stanford2010-py/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/n1c0la5-lab/stanford2010-py/actions/workflows/ci.yml)
[![Coverage](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/n1c0la5-lab/stanford2010-py/badges/coverage.json)](https://github.com/n1c0la5-lab/stanford2010-py/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/stanford2010)](https://pypi.org/project/stanford2010/)
[![Python](https://img.shields.io/pypi/pyversions/stanford2010)](https://pypi.org/project/stanford2010/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

Read **StanForD 2010** harvester files (`.hpr`, `.hprz`) in Python: get a map of the felled
stems (GeoJSON), tables of stems and logs (CSV) and a summary — with no dependencies beyond
the standard library. An optional extra derives the harvested area from the stem positions and
compares it with a declared area ([see below](#harvest-area-and-origin-check)).

## What is StanForD?

StanForD 2010 is the machine data standard for forest machines, maintained by Skogforsk
(Sweden). Harvesters write one XML message per job (`hpr` = harvested production), with the
machine, the species and product (assortment) definitions, every stem that was felled and
every log that was cut from it, including positions when the machine has a GNSS receiver.
Forwarders use the sibling `fpr` messages (not supported yet). This package is an independent
reader; it is not affiliated with Skogforsk.

## Install

```bash
pip install stanford2010            # Python >= 3.11, no runtime dependencies
pip install "stanford2010[area]"    # adds shapely and pyproj for `sfr area` / `sfr verify`
sfr --help
```

Or in a container:

```bash
docker build -t sfr .      # the image includes the [area] extra
docker run --rm -v "$PWD:/data:ro" sfr summary my_file.hpr
```

## Use

```bash
sfr summary FILE [FILE ...] [--json]        # table (or JSON) on the console
sfr export  FILE [FILE ...] --out DIR       # stems.geojson, stems.csv, logs.csv, summary.json, lot.json
            [--anonymize] [--with-area]     # + anonymized.hpr / + area.geojson (see below)
sfr area    FILE [FILE ...] --out DIR       # area.geojson          (needs the [area] extra)
sfr verify  FILE [FILE ...] --area GEOJSON --out DIR   # verify.geojson, verify.json (needs [area])
```

With several files, `export` writes one sub-folder per file name inside `DIR`.
Exit code is 1 if any file could not be read; the others are still processed.

Real output (test file from a Komatsu harvester, see [Data](#data)):

```text
HPR_V0303_MaxiXT_0116_20240424.hpr  (StanForD 3.3, Komatsu Forest 931XC-3)
  felled: 2024-03-15T08:43:05.347000+01:00 .. 2024-03-15T09:50:11.813000+01:00  (59 stems with time)
  stems: 59  (single-tree 59, multi-tree 0, with logs 59)
  stems without coordinate: 0   position source: {'crane_tip': 59}
  position quality: crane_tip
  boom extension read in cm (assumption: centimetres as documented in the StanForD 2010 schema; not confirmed for every manufacturer)
  logs: 105   (units in file: diameter mm, length cm, volume m3; shown as mm / m / m3)
  log volume per category (m3, categories are never added together):
    m3 (price)             6.3043
    m3sob                  7.7460
    m3sub                  6.9681
  by species and product (volumes in m3, one column per category):
    species  product                   logs  m3 (price)   m3sob   m3sub
    -------  ------------------------  ----  ----------  ------  ------
    FURU     Massev_FSC                  33      1.9128  2.1328  1.9128
    FURU     Småt_FSC D13-25,9 HedAlm    17      2.7370  3.1328  2.8635
    FURU     Småt_FSC D13-25,9 shjke      2      0.3640  0.4287  0.3930
    FURU     Unclassified                12      0.0000  0.2468  0.2211
    GRAN     Massev_FSC                  27      1.0145  1.1714  1.0145
    GRAN     Sagt_FSC Mjøsbr D13+         2      0.2760  0.3600  0.3231
    GRAN     Unclassified                12      0.0000  0.2735  0.2401
```

Python API:

```python
from stanford2010 import read_hpr

report = read_hpr("job.hpr")  # .hprz (gzip) works the same way
for stem in report.stems:
    pos = stem.position  # crane tip, else computed crane tip, else machine, else None
    print(stem.key, stem.species_name, stem.dbh_mm, pos and (pos.lon, pos.lat, pos.source))
for log in report.logs:
    print(log.product_name, log.length_m, log.volumes_m3)  # {"m3sob": ..., "m3sub": ...}
```

The result is plain dataclasses (`HarvestReport`, `Stem`, `Log`, ...), see
`src/stanford2010/model.py`.

## Map

[`examples/HPR_V0303_MaxiXT_0116_stems.geojson`](https://github.com/n1c0la5-lab/stanford2010-py/blob/main/examples/HPR_V0303_MaxiXT_0116_stems.geojson)
is the `stems.geojson` of the file above (59 stems). GitHub draws it as a map when you open
it. Each point carries species, felling time, DBH, volume per category and
`coordinate_source` (`crane_tip`, `crane_tip_computed` or `machine`). The matching summary is in
[`examples/HPR_V0303_MaxiXT_0116_summary.json`](https://github.com/n1c0la5-lab/stanford2010-py/blob/main/examples/HPR_V0303_MaxiXT_0116_summary.json).

## Where a stem stood: position sources

| `coordinate_source` | Meaning |
|---|---|
| `crane_tip` | crane tip position as reported by the machine |
| `crane_tip_computed` | calculated here from machine position, machine bearing, boom angle and boom extension |
| `machine` | position of the base machine; the tree stood somewhere within crane reach |

A crane tip is computed only for stems without a reported one, and only if the file's boom data
can be a measurement. The schema allows the extension to be a default value, and real files
show it. Computing is therefore refused for the **whole file** if the bearing or the
extension never changes, or if any extension is over 20 m. The test files show why:

| File | Boom data | Used |
|------|-----------|------|
| `HPR_V0303_MaxiXT_0116` (Komatsu) | bearing and extension vary | not needed, tips are reported |
| `HPR_V0303_MaxiXplorer_*` (Komatsu, 2 files) | extension is the same for every stem | not needed, tips are reported |
| `HPR_V0306_TimberMaticH_021015` (John Deere) | extension is always 10.00 m | no |
| `HPR_V0302_TimberMaticH_020513` (John Deere) | bearing is always 0, extension apparently in mm (schema: cm) | no |
| `HPR_V0300_TimberMaticH_020125` (John Deere) | none | no |

**Plausibility rules** (from Skogforsk, communication December 2026), applied per file and
reported in plain words in `summary.json` (`position_quality.boom_data_reasons`) and on the
console:

- `BoomAngle`: if **more than 5 %** of the angles are exactly 0, the angles of the whole file
  are discarded (known sensor problem); no tip is computed, the source stays `machine`.
  Example: `BoomAngle discarded: 6.9 % zero values (threshold 5 %)`. Exactly 5 % is accepted.
- `BoomExtension`: the same value for every stem is a placeholder, not a measurement (seen as
  1000 for all stems, or one value per crane model), so no tip is computed. If the extension
  varies, but with a standard deviation below **1.0 m**, the summary warns
  (`boom_data_warnings`) and the tips are still computed. Why 1.0 m: in the seven test files
  the extension is either constant or clearly spread; the only file with measured values in
  centimetres (`MaxiXT_0116`) has a standard deviation of 1.10 m, and its computed tips lie
  1.0 m (95 %) from the reported ones. A spread below that error says less than the method's
  own error. No test file lies in between, so this is a reasoned limit, not a calibrated one.
- The **unit** of `BoomExtension` is an assumption: centimetres, as the schema documents. It
  is not confirmed for every manufacturer (one John Deere test file only makes sense in
  millimetres). The summary says so (`boom_extension_unit`, `"assumed": true`).

A reported crane tip (`crane_tip`, from high-precision GNSS) stays the preferred source;
`crane_tip_computed` is the bridge for the machines without one. In the Wood Value Trial 2025
(Skogforsk Arbetsrapport 1272-2026) stump positions recorded with RTK were 0.16 m (Komatsu)
and 0.23 m (John Deere) off on average, without RTK 1.38 m.

**What has been checked, and what has not.** For the 58 stems of `MaxiXT_0116` that have boom
data, the computed tip is 0.8 m (median) and 1.0 m (95 %) from the reported one. This confirms
the formula, not the accuracy in the forest: the machine probably derives its reported tip from
the same sensors. So far no public file with surveyed stumps is known to us, and none of the
test files needs a computed tip. `crane_tip_computed` therefore gets the same 10 m radius as a
machine position unless you set `--computed-radius`.

`sfr summary` rates the positions of a file (`position quality`):

- `crane_tip`: every stem has a crane tip
- `limited`: every stem has a position, but some only the machine position, or the boom
  extension never changes, so that reported tips may rest on a default value
- `incomplete`: at least one stem has no position
- `none`: no positions

A file without standard boom data (such as the 2.1 test file) can be rated `crane_tip`
although its tips rest on a default extension; the summary then says that boom data is missing.

## Lot manifest (`lot.json`)

`sfr export` also writes `lot.json`, a neutral description of the file for other systems
(an ERP, a sawmill's intake, a due-diligence tool). It is a data format, not an integration.

| Field | Content |
|-------|---------|
| `source` | file name, **SHA-256 of the file as stored** (compressed or not), StanForD version, creation date |
| `objects` | harvesting object(s) of the file: key, name, user ID |
| `machine`, `period` | as in `summary.json` (first and last felling) |
| `species` | per species: stems and log volume per category |
| `stems`, `logs`, `volume_m3` | counts; volumes **per category, never added together** (same figures as `summary.json`) |
| `area_ha`, `area_geojson` | size of the area and path of `area.geojson`; `null` unless `--with-area` is given |
| `position_quality` | the block of `summary.json` |
| `anonymized` | `true` with `--anonymize` (an anonymized copy was written; object names stay) |
| `eudr_reference`, `eudr_verification` | always `null`: filled by the receiving system |

`--with-area` builds `area.geojson` with the default radii (needs the `[area]` extra). The
JSON schema is
[`schemas/lot.schema.json`](https://github.com/n1c0la5-lab/stanford2010-py/blob/main/schemas/lot.schema.json)
(format version 1.0); an example is
[`examples/HPR_V0303_MaxiXT_0116_lot.json`](https://github.com/n1c0la5-lab/stanford2010-py/blob/main/examples/HPR_V0303_MaxiXT_0116_lot.json).
It is this package's own schema and is kept apart from the Skogforsk
schemas in `tests/schemas/`, which stay unmodified. The tests validate the `lot.json` of all
seven test files against it and compare the volumes with `summary.json`.

## Anonymized export (`--anonymize`)

`stems.geojson`, `stems.csv`, `logs.csv` and `summary.json` never contain contact data: the
reader does not take it over. The source file itself does (operator, machine owner, logging
contractor, forest owner). `sfr export --anonymize` therefore:

- writes `anonymized.hpr`, a copy of the input (unpacked if it was `.hprz`) in which first
  and last names, e-mail, phone, fax, addresses, business name and business ID are masked.
  Only these values change; the copy stays valid against the schema and gives the same
  summary.
- keeps the object and sub-object names and the operator's free text (`TextFromMachine`), in
  the copy and in `lot.json`. They name the stand or compartment and the cut, which are often
  public anyway, and make the copy useful. If an object is named after a person, rename it
  at the source before passing the file on.

After masking, the copy is parsed again; if any of these fields still carries an unmasked
value (for example a namespace prefix the text rules do not see), the export stops with an
error and writes nothing. The test uses a synthetic file with invented values and scans every
output for them (0 hits). Not masked: IDs such as `MachineUserID` or `OperatorUserID`,
product names (they may name a buyer) and the file name.

## Harvest area and origin check

*Needs the optional extra: `pip install "stanford2010[area]"` (shapely >= 2, pyproj).*

A harvester logs where every tree was cut, so its file is a witness for the **origin of the
wood that is independent of the paperwork**: the machine does not know what area was declared.
`sfr area` turns the stem positions into an area, `sfr verify` checks the stems against an area
someone has declared. This is a plausibility check on the *place*. It is **not** a legal
statement, it does not replace the geolocation required by the EU Deforestation Regulation,
and it knows nothing about ownership, parcels or certification (no cadastre data is used).
It is meant as a cross-check for operators who have to provide geolocation data anyway.

Since Regulation (EU) 2025/2650 (amending the EUDR, OJ L 2025/2650 of 23.12.2025, CELEX
32025R2650), a *micro or small primary operator* (Article 2, point 15a: a natural person or a
micro or small undertaking established in a country classified as low risk, placing on the
market what it has itself harvested there) may give the postal address of the plots of land
instead of their geolocation (Article 4a(5)). The area computed here is an independent
cross-check of where the trees were cut. It does not replace a geolocation where one is
required, and it is not a statement about who must provide what.

### `sfr area`

```bash
sfr area HPR_V0303_MaxiXT_0116_20240424.hpr --out out/ --producer-country NO
```

```text
area: 0.2701 ha in 4 part(s)  (EPSG:32632)
  stems: 59 total, 59 used, 0 without coordinate
  position sources: {'crane_tip': 59}
  assumed radii: crane tip 5 m, computed tip 10 m, machine 10 m; gap closing 5 m
  wrote out/area.geojson
```

How the area is built (all numbers are **assumptions** and are written into the result):

1. One circle per stem. Radius by the source of the position: **crane tip** `--tip-radius`
   (default 5 m: the tree stood there, plus GNSS error) or **machine position** `--reach-radius`
   (default 10 m: the tree stood within crane reach; in the Komatsu test file the crane tip is
   6.1 m (median) and 9.0 m (maximum) from the machine). A **computed crane tip** gets
   `--computed-radius` (default 10 m, see above).
2. The circles are united; small gaps are closed (`--gap`, default 5 m: buffer by +5 m, then
   -5 m; `--gap 0` turns it off).
3. All geometry is computed in metres in the UTM zone of the stems' centroid (here EPSG:32632),
   never in degrees, and written back to WGS84.

`area.geojson` is a FeatureCollection with one Feature (Polygon or MultiPolygon, `[lon, lat]`,
6 decimals, closed rings, exterior counter-clockwise as in RFC 7946). Its properties hold
`area_ha` (also as `Area`, the property name of the EU system), the stem counts (total / used /
without coordinate), the radii and the gap, the position sources and the projection. Stems
without a position are counted and are *not* part of the area. `--producer-country XX` sets
`ProducerCountry` (ISO 3166-1 alpha-2, capitals, checked against a fixed list; invalid is an
error, exit 2); without the option the field is left out and nothing is guessed. Coordinates
are always written with exactly six decimals (`11.228990`, not `11.22899`), because the EU
system counts the digits of the text. If any input file cannot be
read, nothing is written (an area from the readable part alone would be too small).

Real values of the two test files with machine data from different makers:

| File | Stems | Position source | Area |
|------|------:|-----------------|-----:|
| `HPR_V0303_MaxiXT_0116` (Komatsu) | 59 | crane tip (r 5 m) | 0.27 ha |
| `HPR_V0306_TimberMaticH_021015` (John Deere) | 141 | machine only (r 10 m) | 0.46 ha |

The Deere file has no crane tip position, so its area is a corridor of ±10 m around the
machine track, not the stand. Such an area is an *under*-estimate of the cut stand and an
over-estimate of the precision of each stem; that is why the radius per source is reported.
[`examples/HPR_V0303_MaxiXT_0116_area.geojson`](https://github.com/n1c0la5-lab/stanford2010-py/blob/main/examples/HPR_V0303_MaxiXT_0116_area.geojson)
is the first one; GitHub draws it.

### `sfr verify`

```bash
sfr verify HPR_V0303_MaxiXT_0116_20240424.hpr \
    --area examples/HPR_V0303_MaxiXT_0116_declared_area.geojson --out out/
```

```text
verify: 59 stems with coordinate against 1 declared polygon(s), 0.4422 ha
  inside: 55   edge: 1   outside: 3
  largest distance: 68.8 m   (tolerance: crane tip 5 m, computed tip 10 m, machine 10 m)
  result: STEMS OUTSIDE THE DECLARED AREA
  wrote out/verify.geojson and out/verify.json
```

Each stem is *inside* (on or within a declared polygon), at the *edge* (outside, but no farther
than the tolerance) or *outside*. The tolerance defaults to the radius of the stem's position
source (5 m crane tip, 10 m computed tip or machine; `--tolerance M` sets one value for all stems). Distances
are metres in the UTM zone of the stems. The declared area may be a Polygon, a MultiPolygon,
a Feature or a FeatureCollection with several areas (a bare geometry also works); an invalid
polygon (for example a self-intersection) or a position outside the lon/lat range is an
error, not silently repaired. Stems without a position are counted ("not checked") and never
counted as inside.

If the declared area is in another coordinate system, name it with `--crs`. Example: Romanian
forest areas in Stereo 70 with `--crs EPSG:3844`. Coordinates are read as
`[easting, northing]`. Without `--crs` the file must be WGS84, and coordinates that are no
degrees are an error. The datum shift is the one PROJ chooses (for EPSG:3844 it states an
accuracy of 3 m).

`verify.geojson` holds the stems that are not inside (edge and outside, with `distance_m`),
`verify.json` the counts, the tolerance and the same findings. **Exit code:** `0` all stems
inside or at the edge, `1` at least one stem outside the tolerance, `2` the check could not
run (unreadable file, invalid declared area, missing extra). Scripts and CI can rely on that.

**The declared area in `examples/` is a constructed example**, not a real parcel boundary:
[`HPR_V0303_MaxiXT_0116_declared_area.geojson`](https://github.com/n1c0la5-lab/stanford2010-py/blob/main/examples/HPR_V0303_MaxiXT_0116_declared_area.geojson)
is the convex hull of the stem positions of the test file, leaving out four stems on purpose
(one just beyond the edge, three about 60-70 m away), buffered by 2 m. The results are in
[`..._verify.json`](https://github.com/n1c0la5-lab/stanford2010-py/blob/main/examples/HPR_V0303_MaxiXT_0116_verify.json) and
[`..._verify.geojson`](https://github.com/n1c0la5-lab/stanford2010-py/blob/main/examples/HPR_V0303_MaxiXT_0116_verify.geojson).

### Limits of this check

- The result is only as good as the assumed radii and the GNSS quality of the machine;
  a machine position is only "somewhere within crane reach".
- A computed crane tip has not been checked against surveyed stumps (see
  [position sources](#where-a-stem-stood-position-sources)).
- Several files are pooled into one area / one comparison; the user must pass files that
  belong to the same job.
- Distances are measured in one UTM zone and are meant for the local scale of a harvest site
  (hundreds of metres to a few kilometres). A declared area on another continent is reported
  as outside with an approximate distance.
- An in-range swapped longitude/latitude pair in the declared area cannot be detected as such;
  it shows up as a large distance.
- No cadastre, ownership or permit data is loaded.

## Rules the reader follows

- **Units come from the file header** (`diameterUnit`, `lengthUnit`, `volumeUnit`) and are
  converted to mm / m / m3 on reading. A missing or unknown unit is an error, never a guess.
- **Volume categories are never mixed.** `m3sob`, `m3sub`, `m3 (price)` and the `...Estimated`
  variants stay separate everywhere (own columns, own sums).
- **Position per stem:** the crane tip position at felling is preferred, then a
  computed crane tip, then the base machine position. Which one was used is in
  `coordinate_source`.
- **GeoJSON uses `[longitude, latitude]`** (RFC 7946).
- **Nothing is dropped silently.** Stems without a usable WGS84 position are counted
  ("stems without coordinate") in the summary and CLI, kept in `stems.csv` and named in
  `stems.geojson` (`stems_without_coordinate`); they cannot be drawn. Unknown StanForD
  versions, a wrong namespace, broken XML or corrupt gzip give a clear error message.
- Product names are not unique in the files; `logs.csv` therefore also has `product_key`.

## Limits

- Reads `hpr` only. No `.fpr` (forwarder), no `.mom`/`.hqc`, no pile lists.
- A distance between the GNSS antenna and the crane pivot is not corrected when a crane tip is
  computed.
- Only WGS84 positions are used; supported StanForD major versions are 2.x and 3.x (tested
  on 2.1, 3.0, 3.2, 3.3, 3.6).
- Supported units: diameter mm/cm/dm/m/in, length mm/cm/dm/m/in/ft, volume m3/dm3/l/ft3.
  Only mm, cm and m3 occur in the test files.
- The whole file is read into memory; plain Python `xml.etree` is used (fine for files in
  the megabyte range, not tuned for gigabytes). Do not feed untrusted files to any XML parser
  without size limits; gzip content is capped at 512 MiB.
- Parquet output is not implemented.
- `sfr` does not validate its input against the schemas; only the test files are validated
  (see [Schema validation](#schema-validation)).

## Data

The seven test files in `tests/data/` are real harvester files from the
[sf2010r](https://github.com/hbelbo/sf2010r) project (MIT licence, copy in
`tests/data/LICENSE-sf2010r*`), taken at a fixed commit with the personal and company
contact fields masked (nothing else is changed); provenance and SHA-256 per file are in
[`tests/data/SOURCE.md`](https://github.com/n1c0la5-lab/stanford2010-py/blob/main/tests/data/SOURCE.md). The coordinates are real
forest locations in Norway that the upstream project has already published.

## Schema validation

All seven test files are valid against the official StanForD 2010 schema of the version they
declare (2.1, 3.0, 3.2, 3.3, 3.6). The test suite checks this on every run, without network
access, and also checks that deliberately broken copies are rejected.

The schemas in `tests/schemas/` are published by Skogforsk and are included unmodified with
permission of Skogforsk. Source, version and SHA-256 per file are in
[`tests/schemas/SOURCE.md`](https://github.com/n1c0la5-lab/stanford2010-py/blob/main/tests/schemas/SOURCE.md). They are used by the tests only and are
not part of the installed package.

What a valid file does not prove: manufacturers may put their own data into `Extension`
elements, which the schemas leave open, and the schemas check structure and data types, not
whether a measured value is plausible.

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev,area]"     # ".[dev]" alone also works: the area tests are then skipped
ruff check . && ruff format --check . && mypy && pytest
python tools/reference_counts.py tests/data/HPR_*.hpr
```

`tools/mask_personal_data.py` applies the masking rules of `stanford2010.anonymize` to test
files in place (`--check` only reports).

The expected values in `tests/test_reference_values.py` come from `tools/reference_counts.py`,
which counts with regular expressions and with `xml.etree` and does not import the package.

Releases: raise the version in `pyproject.toml` and `src/stanford2010/__init__.py`, add a
section to `CHANGELOG.md`, then push a tag `vX.Y.Z` on `main`. The release workflow tests the
built package and publishes it to PyPI.

## Licence

MIT, see [LICENSE](https://github.com/n1c0la5-lab/stanford2010-py/blob/main/LICENSE). Test data: MIT, see above. The MIT licence does not cover the
StanForD 2010 schemas in `tests/schemas/`; they are published by Skogforsk and included
unmodified with permission.
