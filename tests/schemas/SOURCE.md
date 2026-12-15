# Schema provenance

The `.xsd` files in this directory are the official StanForD 2010 XML schemas.

- Publisher: Skogforsk (Forestry Research Institute of Sweden), which maintains the standard
- Source page: <https://www.skogforsk.se/english/projects/stanford/>
- Retrieved: 2026-12-15
- Status: **unmodified, included with permission of Skogforsk**
- Licence: the MIT licence of this repository does **not** apply to these files. The files
  themselves contain no licence or copyright notice.

Please do not edit, reformat or convert the files. `.gitattributes` switches off line ending
conversion for them (some use CRLF, some LF, exactly as published), and
`tests/test_schema_validation.py` compares them with the checksums below. If you need the
schemas for your own work, take them from Skogforsk.

Only the schemas needed for `hpr` (harvested production) files in the versions that occur in
`tests/data/` are included: `HarvestedProduction` and the one file it includes,
`StanForD2010CommonDefinitions`. The release archives also contain the other message types,
the code lists and variants without documentation; those are not copied here. The schemas are
used by the tests only and are not part of the installed package.

## Releases

| Version | Version date | Archive | SHA-256 of the archive |
|---------|--------------|---------|------------------------|
| 2.1 | 2013-02-05 | <https://www.skogforsk.se/contentassets/1a68cdce4af1462ead048b7a5ef1cc06/stanford2010_release_2.1.zip> | `7f48eb8c8f351e6bb44bdfe060689d0e16cbdd3897ae2ed50b57dad3e41a2d0c` |
| 3.0 | 2014-02-06 | <https://www.skogforsk.se/contentassets/1a68cdce4af1462ead048b7a5ef1cc06/stanford2010_release_3.0.zip> | `80013411a6f35e253f2d2f6f2ef35105870fabdb015a1a42f0fe952b759a7a49` |
| 3.2 | 2016-02-04 | <https://www.skogforsk.se/contentassets/1a68cdce4af1462ead048b7a5ef1cc06/stanford2010_release_3.2.zip> | `b5092fe83cbb28ac121db3723f95bbb3117912f4d4cb4317fbe7f8d9c9191c01` |
| 3.3 | 2017-02-06 | <https://www.skogforsk.se/contentassets/1a68cdce4af1462ead048b7a5ef1cc06/stanford2010_release_3.3.zip> | `bdd24b9d4e933ad8e2bff690d022173ed3045fda15aec3339303e5392db28305` |
| 3.6 | 2020-02-07 | <https://www.skogforsk.se/contentassets/1a68cdce4af1462ead048b7a5ef1cc06/stanford2010_release_3.6.zip> | `b440dce9d0f4fc2e5372da9c160d943e8e687941801ae423b4fc2a16b446d182` |

## Files

| File | SHA-256 |
|------|---------|
| `2.1/HarvestedProduction_V2p1.xsd` | `7769ba40b7dbaeaf61242e591c3cafcd702d3eb02aa145b77220b6f905054cc1` |
| `2.1/StanForD2010CommonDefinitions_V2p1.xsd` | `57da7536c1444f28892b32b5106416ca6e091ebd1574a2b261f8a5d6ed30438d` |
| `3.0/HarvestedProduction_V3p0.xsd` | `1d99f76bf0ae35137861b5b90ea73a4283360d86814d4b9af4a14fa08aaaa365` |
| `3.0/StanForD2010CommonDefinitions_V3p0.xsd` | `b5a3c3c2dd2f6a14a8b0a3469c766ad4d40ee4f9e2cb2bb6f5e59278f49fddfb` |
| `3.2/HarvestedProduction_V3p2.xsd` | `b848216e270a9ed8b0ce8e8bed7fd5f7ae77c12f09a067604b1da4f6faf18162` |
| `3.2/StanForD2010CommonDefinitions_V3p2.xsd` | `409bf2e469f14eadf87a6f4f1e3f69cd542c62ba34dfcdb78f0cfb06312f4f43` |
| `3.3/HarvestedProduction_V3p3.xsd` | `388cd233086fc5942bb3be27792eeef1855225d642a4c8c1b9868fa035f61089` |
| `3.3/StanForD2010CommonDefinitions_V3p3.xsd` | `5eebc1b8aee87f1c999afc1dadaecae341635b52cde0195323d5689880ac39a5` |
| `3.6/HarvestedProduction_V3p6.xsd` | `9aad1cbd28cf7c08c15c75307db597901d8acd5134bb205972d3258d450a9174` |
| `3.6/StanForD2010CommonDefinitions_V3p6.xsd` | `b73824add4950aeb860c94a510516582a109d4686e96286665f40069a5625417` |
