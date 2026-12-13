# Test data provenance

The `HPR_*.hpr` files in this directory are real harvester production files
(StanForD 2010, `hpr` message type) taken from the
[`hbelbo/sf2010r`](https://github.com/hbelbo/sf2010r) repository
(folder `inst/extdata`), published there under the MIT license.

- Upstream commit: `f88a85dda5ed0702cca02a1ba31c9ba10049982b`
- Download URL pattern: `https://raw.githubusercontent.com/hbelbo/sf2010r/f88a85dda5ed0702cca02a1ba31c9ba10049982b/inst/extdata/<file>`
- License files of the upstream project, copied from the same commit:
  `LICENSE-sf2010r` (= upstream `LICENSE`) and `LICENSE-sf2010r.md` (= upstream `LICENSE.md`).
- The files are used as data only (parsed as XML); nothing in them is executed.
- Some files start with a UTF-8 byte order mark; it is kept.

## Masked personal data

The upstream files are public (MIT), but they contain data that refers to persons
and companies: names of machine operators, contact details of contractors and
owners (name, phone, e-mail, street address) and the names and registration numbers of
companies (logging contractor, machine owner, product buyers and destinations). Placeholder
values in some files look like e-mail addresses. Because this copy is published in a
new repository, these fields are masked in our copy. Only the text content of the following
elements was replaced, and only where it was not empty:

| Element | Replacement |
|---------|-------------|
| `FirstName` | `Operator` (inside `OperatorDefinition`) or `Contact` |
| `LastName` | number: the `OperatorKey`, otherwise order of appearance |
| `Email` | `operator<n>@example.invalid` or `contact<n>@example.invalid` |
| `Phone`, `Fax` | `0000000` |
| `Street`, `City`, `Province`, `Country` | `masked` |
| `BusinessName` | `Business <n>` (order of first appearance in the file) |
| `BusinessID` | `000000` |

Everything else (stems, logs, volumes, coordinates, products, species, machine data, IDs) is
byte-for-byte the upstream content: the masking works on the raw text, so indentation, line
endings and the byte order mark are untouched. `tools/mask_personal_data.py` does the
masking (idempotent; `--check` reports unmasked values) and `tools/reference_counts.py`
gives the same numbers before and after.

`tests/test_data_integrity.py` checks the hashes below against the files, and
`tests/test_no_personal_data.py` checks that no contact field outside the mask pattern remains.
"Upstream SHA-256" is the hash of the file as published at the commit above; "Masked
SHA-256" is the hash of the file in this repository.

| File | Upstream SHA-256 | Masked SHA-256 |
|------|------------------|----------------|
| `HPR_V0201_MaxiXplorer_0310_20170309.hpr` | `842849f27d21ab76be60c6c8708799bddf6221c8f7a497b5452953760bd3b4cd` | `f303703b464708e1c22a6eeae2ce1c6c59b3b61513de74a67d2fcf0d932c92fe` |
| `HPR_V0300_TimberMaticH_020125_20210211.hpr` | `f5020d22458343c84316e0214358a6a7a20d41107766503d9f4e66acd887b8fa` | `33d25f0da1c15a2c538e53ea1691f46e7a4e8f8657c93bd5207aa1623c3fd7f1` |
| `HPR_V0302_TimberMaticH_020513_20240117.hpr` | `5d4f2baccb18166d0fe8e9af95f723dbb47e7b728429bf61eba851bb09f41f9c` | `6cd4137bfc2c69db7f4335a2c16d48eccaa61b9b1b21aa31de052b6a2f9bd55c` |
| `HPR_V0303_MaxiXT_0116_20240424.hpr` | `a6d5792995d273105ee0b18cdf6b239f7aa54b59d89f358dc99e6be011883cd4` | `1b78a3659c66b676f51da2247593a7136bd0249c72d15db1bb81a6f63db18bb9` |
| `HPR_V0303_MaxiXplorer_031900_20200320_MTPS.hpr` | `4ba11752acefcfb80c923846f744ddc12cc4a0c5d5746dffd92053bf70bde9e0` | `87966fc19ae2be36de5d5a3139ecf3b78252029edde53dd48b90d953ef85a410` |
| `HPR_V0303_MaxiXplorer_0324_20220424.hpr` | `5fcd436b9a99b529824ab06df2431e3e577cfb0e4d4f677c281c928292d2c5d5` | `eff9070be22b301da83a5f953695b1b591f0200478dea208696e7a3a7947f822` |
| `HPR_V0306_TimberMaticH_021015_20241119.hpr` | `89c021c32226c22fceab5a886e39b38788f76f1ce8d6dc55edb51388d8c321a9` | `2801f763c3a384787c6d79d55c260bbf3c21340fc7fc748f99ca51791c60e462` |
