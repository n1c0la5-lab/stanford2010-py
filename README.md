# stanford2010-py

Read **StanForD 2010** harvester files (`.hpr`, `.hprz`) in Python: get a map of the felled
stems (GeoJSON), tables of stems and logs (CSV) and a summary — with no dependencies beyond
the standard library.

## What is StanForD?

StanForD 2010 is the machine data standard for forest machines, maintained by Skogforsk
(Sweden). Harvesters write one XML message per job (`hpr` = harvested production), with the
machine, the species and product (assortment) definitions, every stem that was felled and
every log that was cut from it, including positions when the machine has a GNSS receiver.
Forwarders use the sibling `fpr` messages (not supported yet). This package is an independent
reader; it is not affiliated with Skogforsk.

## Install

```bash
pip install .            # from a clone; Python >= 3.11, no runtime dependencies
sfr --help
```

Or in a container:

```bash
docker build -t sfr .
docker run --rm -v "$PWD:/data:ro" sfr summary my_file.hpr
```

## Use

```bash
sfr summary FILE [FILE ...] [--json]        # table (or JSON) on the console
sfr export  FILE [FILE ...] --out DIR       # stems.geojson, stems.csv, logs.csv, summary.json
```

With several files, `export` writes one sub-folder per file name inside `DIR`.
Exit code is 1 if any file could not be read; the others are still processed.

Real output (test file from a Komatsu harvester, see [Data](#data)):

```text
HPR_V0303_MaxiXT_0116_20240424.hpr  (StanForD 3.3, Komatsu Forest 931XC-3)
  felled: 2024-03-15T08:43:05.347000+01:00 .. 2024-03-15T09:50:11.813000+01:00  (59 stems with time)
  stems: 59  (single-tree 59, multi-tree 0, with logs 59)
  stems without coordinate: 0   position source: {'crane_tip': 59}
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

report = read_hpr("job.hpr")            # .hprz (gzip) works the same way
for stem in report.stems:
    pos = stem.position                 # crane tip if present, else machine, else None
    print(stem.key, stem.species_name, stem.dbh_mm, pos and (pos.lon, pos.lat, pos.source))
for log in report.logs:
    print(log.product_name, log.length_m, log.volumes_m3)   # {"m3sob": ..., "m3sub": ...}
```

The result is plain dataclasses (`HarvestReport`, `Stem`, `Log`, ...), see
`src/stanford2010/model.py`.

## Map

[`examples/HPR_V0303_MaxiXT_0116_stems.geojson`](examples/HPR_V0303_MaxiXT_0116_stems.geojson)
is the `stems.geojson` of the file above (59 stems). GitHub draws it as a map when you open
it. Each point carries species, felling time, DBH, volume per category and
`coordinate_source` (`crane_tip` or `machine`). The matching summary is in
[`examples/HPR_V0303_MaxiXT_0116_summary.json`](examples/HPR_V0303_MaxiXT_0116_summary.json).

## Rules the reader follows

- **Units come from the file header** (`diameterUnit`, `lengthUnit`, `volumeUnit`) and are
  converted to mm / m / m3 on reading. A missing or unknown unit is an error, never a guess.
- **Volume categories are never mixed.** `m3sob`, `m3sub`, `m3 (price)` and the `...Estimated`
  variants stay separate everywhere (own columns, own sums).
- **Position per stem:** the crane tip position at felling is preferred, otherwise the base
  machine position. Which one was used is in `coordinate_source`. The crane tip is *not*
  computed from boom angle and reach (see Limits).
- **GeoJSON uses `[longitude, latitude]`** (RFC 7946).
- **Nothing is dropped silently.** Stems without a usable WGS84 position are counted
  ("stems without coordinate") in the summary and CLI, kept in `stems.csv` and named in
  `stems.geojson` (`stems_without_coordinate`); they cannot be drawn. Unknown StanForD
  versions, a wrong namespace, broken XML or corrupt gzip give a clear error message.
- Product names are not unique in the files; `logs.csv` therefore also has `product_key`.

## Limits

- Stage 1 reads `hpr` only. No `.fpr` (forwarder), no `.mom`/`.hqc`, no pile lists.
- No crane tip calculation from `BoomPositioning`; stems that only have a machine position
  are drawn at the machine position.
- Only WGS84 positions are used; supported StanForD major versions are 2.x and 3.x (tested
  on 2.1, 3.0, 3.2, 3.3, 3.6).
- Supported units: diameter mm/cm/dm/m/in, length mm/cm/dm/m/in/ft, volume m3/dm3/l/ft3.
  Only mm, cm and m3 occur in the test files.
- The whole file is read into memory; plain Python `xml.etree` is used (fine for files in
  the megabyte range, not tuned for gigabytes). Do not feed untrusted files to any XML parser
  without size limits; gzip content is capped at 512 MiB.
- Parquet output is not implemented.
- The StanForD standard itself is published by Skogforsk; its licence terms were not
  checked, this package only reads files and contains no part of the specification.

## Data

The seven test files in `tests/data/` are real harvester files from the
[sf2010r](https://github.com/hbelbo/sf2010r) project (MIT licence, copy in
`tests/data/LICENSE-sf2010r*`), taken at a fixed commit with the personal and company
contact fields masked (nothing else is changed); provenance and SHA-256 per file are in
[`tests/data/SOURCE.md`](tests/data/SOURCE.md). The coordinates are real
forest locations in Norway that the upstream project has already published.

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
ruff check . && ruff format --check . && mypy && pytest
python tools/reference_counts.py tests/data/HPR_*.hpr
```

The expected values in `tests/test_reference_values.py` come from `tools/reference_counts.py`,
which counts with regular expressions and with `xml.etree` and does not import the package.

## Licence

MIT, see [LICENSE](LICENSE). Test data: MIT, see above.
