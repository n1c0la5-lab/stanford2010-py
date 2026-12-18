# Changelog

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
