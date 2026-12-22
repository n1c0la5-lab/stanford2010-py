# Changelog

## 0.4.1

- `sfr export --anonymize` masks the contact fields only. Object and sub-object names and
  `TextFromMachine` are kept, in `anonymized.hpr` and in `lot.json` (0.4.0 masked them and left
  the object names out of `lot.json`).

## 0.4.0

- Plausibility rules for boom data (Skogforsk, communication December 2026): more than 5 %
  `BoomAngle` values exactly 0 discard the angles of the file; an extension with a standard
  deviation below 1.0 m gives a warning; the unit of `BoomExtension` is reported as an
  assumption. New fields in `position_quality`: `boom_data_reasons`, `boom_data_warnings`,
  `boom_angle_zero_share`, `boom_angle_zero_share_threshold`, `boom_extension_spread_m`,
  `boom_extension_unit`.
- `sfr export` writes `lot.json` (schema: `schemas/lot.schema.json`); `--with-area` adds
  `area.geojson` and its size.
- `sfr export --anonymize` writes `anonymized.hpr` with contact fields and object names masked
  and leaves object names out of `lot.json`.
- `HarvestReport` has the new fields `objects` and `source_sha256`.

## 0.3.0

First release on PyPI.

- New position source `crane_tip_computed`: crane tip from machine position, bearing, boom angle
  and boom extension. Refused for files whose bearing or extension never changes, or whose
  extension is implausibly long.
- `sfr summary` rates the positions of a file (`position_quality`).
- `sfr verify --crs EPSG:n` for declared areas that are not in WGS84.
- `sfr area` / `sfr verify`: new option `--computed-radius`. `area.geojson` has the new property
  `computed_radius_m`, `verify.json` the new field `declared_crs`.

## 0.2.0

- `sfr area` (harvest area from stem positions) and `sfr verify` (comparison with a declared area).
- Test files validated against the official StanForD 2010 schemas.

## 0.1.0

- Read `.hpr` / `.hprz`; `sfr summary` and `sfr export`.
