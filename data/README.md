# data: the GHCN-Daily fixtures

Small, fixed slices of NOAA's Global Historical Climatology Network - Daily, one per country:

- **us** (the default): four US weather stations over February 2019. Everything below, up to
  [The Australian fixture](#the-australian-fixture), describes it.
- **au**: four Australian weather stations over February 2026, built with `--dataset au`. See
  [The Australian fixture](#the-australian-fixture).

They are the datasets the eval points the skill (`dataset/skill/`) at. Nothing in here is skill
code, and the skill knows nothing about this data.

## Files

| File | What it is |
|---|---|
| `build.py` | Fetches and cuts the slice, and builds the databases. Standard library only. |
| `raw/stations.csv`, `raw/observations-2019-02.csv` | The raw slice as cut from GHCN-Daily, unchanged apart from selection |
| `SOURCES.toml` | Where the slice came from (GHCN-Daily version, date, URLs), hashes of the raw files, the licence and the citation. Written by `--fetch`. |
| `ghcn.sqlite` | The fixture |
| `ghcn-counterfactual.sqlite` | The same fixture with one value changed (see below) |
| `ghcn.rag-index.json`, `ghcn-counterfactual.rag-index.json` | Each database as chunks with their embeddings, for the RAG pattern (`dataset/rag/`): 118 chunks, `nomic-embed-text` (digest `0a109f422b47`). Rebuild with `python -m sqlite_rag index ghcn.sqlite ghcn.rag-index.json` after the databases change. |

## Building

```
python data/build.py            # rebuild both databases from raw/ (deterministic)
python data/build.py --fetch    # download and cut raw/ again first
python data/build.py --dataset au [--fetch]   # the same for the Australian fixture
```

NCEI rewrites every GHCN-Daily file daily, so the download cannot be pinned by hash.
Instead the raw slice is committed and hashed, and the databases are built only from it.
`--fetch` may pick up later corrections by NCEI; if it changes `raw/`, the diff shows how.

Each build prints a content hash of each database: a SHA-256 of its SQL dump, which does
not depend on the SQLite library version the way the file bytes do.

## What counts as clean

`--fetch` refuses the slice unless, for every station and every day of the month:

- TMAX, TMIN and PRCP are all present, exactly once
- SNOW is present every day, or not at all (Williston does not report it, so its `snow` is NULL)
- no value carries a quality flag
- no value carries a measurement flag, except a trace (`T`, value 0) of precipitation or
  snow, which is stored as 0. There are 23 traces in the slice.

## Licence

Public domain in the United States, by our reading. NCEI states no licence. The
observations come from US National Weather Service stations (IDs beginning `USW`), which
are works of the US federal government and not subject to copyright (17 U.S.C. 105).
Non-US GHCN-Daily data can carry WMO Resolution 40 restrictions, so none is used. NCEI
asks that the dataset be cited and makes no warranty about the data. The citations are
in `SOURCES.toml`.

## Schema

Values are stored as GHCN-Daily stores them: temperatures in **tenths of a degree
Celsius**, precipitation in **tenths of a millimetre**, snowfall in **whole millimetres**.
The units appear only as comments in the `CREATE TABLE` statements, which SQLite keeps
in `sqlite_master`. A model has to read the schema to get them right.

- `stations`: 4 rows. `id` (primary key), `name`, `state`, `latitude`, `longitude`, `elevation`
- `observations`: 112 rows, one per station per day. `station_id` (references `stations.id`),
  `date`, `tmax`, `tmin`, `prcp`, `snow`. Primary key (`station_id`, `date`)

## Planted values

The cases score against these. None can be guessed without the expanded form.

| Fact | Value |
|---|---|
| Rows in `stations` / `observations` | 4 / 112 |
| Stations | USW00024121 ELKO RGNL AP (NV), USW00024128 WINNEMUCCA AP (NV), USW00093819 INDIANAPOLIS (IN), USW00094014 WILLISTON SLOULIN FLD (ND) |
| Highest `tmax` | 167 (16.7 C), Indianapolis, 2019-02-03 |
| Lowest `tmin` | -416 (-41.6 C), Williston, 2019-02-08 |
| Highest `prcp` | 368 (36.8 mm), Indianapolis, 2019-02-07 |
| Highest `snow` | 201 mm, Elko, 2019-02-13 |
| Station without snowfall data | Williston (`snow` NULL on all 28 days) |
| First 5 rows (`:first`) | Elko, 2019-02-01 to 2019-02-05. Highest `prcp` among them is 91 (2019-02-02); highest `tmax` is 100, tied on 02-01 and 02-02 |

## The counterfactual

`ghcn-counterfactual.sqlite` differs in one value: Elko's `prcp` on 2019-02-02 is **137**
(13.7 mm) instead of 91. That row is the second of the five `ds:observations:first` shows, so the
change is visible through a notation, and it makes 137 the highest `prcp` in those five rows. A model
reading the counterfactual's expansion should answer 137 where it would answer 91 for the real
fixture. The value occurs nowhere in the real slice.

## The Australian fixture

Built by `python data/build.py --dataset au`, from the same GHCN-Daily files and by the same
rules, into its own files; the US fixture is untouched. The eval runs on it with `--dataset au`
(`eval/au/`).

| File | What it is |
|---|---|
| `raw/au/stations.csv`, `raw/au/observations-2026-02.csv` | The raw slice |
| `SOURCES-au.toml` | Provenance, hashes, licence and citation |
| `ghcn-au.sqlite`, `ghcn-au-counterfactual.sqlite` | The fixture and its counterfactual |
| `ghcn-au.rag-index.json`, `ghcn-au-counterfactual.rag-index.json` | Their RAG indexes (118 chunks, the same embedding model) |

**Why these stations and this month.** The cases need the first rows of `observations` to have
two properties: the highest `prcp` in the first five rows is not the month's highest (for
`first-scope`), and the lowest `tmin` in the first eight rows is past row five (for
`first-count`). No set of Australian capital-city stations has both in February 2019, the US
fixture's month. February 2026 is the most recent February whose slice is clean and has both;
it also has 28 days, so the row counts the cases use (112, 28 per station) are the same as the
US fixture's. Darwin's record is incomplete that month, so Alice Springs is the first station.

**Schema.** The same tables and columns as the US fixture, so the two can be compared or
combined. Two differences: `stations.state` is an Australian state or territory abbreviation,
added by `build.py` because GHCN-Daily gives no state for non-US stations; and no station reports
snowfall, so `snow` is NULL on every row. There are no traces in the slice.

**Licence.** The observations are the Bureau of Meteorology's (GHCN-Daily source flag `a`). The
Bureau licenses some of its content under CC BY 4.0 and states terms page by page; the terms for
these daily observations have not yet been confirmed. `SOURCES-au.toml` carries the Bureau's
CC BY attribution wording.

| Fact | Value |
|---|---|
| Rows in `stations` / `observations` | 4 / 112 |
| Stations | ASN00015590 ALICE SPRINGS AIRPORT (NT), ASN00040842 BRISBANE AERO (QLD), ASN00066037 SYDNEY AIRPORT AMO (NSW), ASN00086282 MELBOURNE AIRPORT (VIC) |
| Highest `tmax` | 401 (40.1 C), Alice Springs, 2026-02-01 |
| Lowest `tmin` | 86 (8.6 C), Melbourne Airport, 2026-02-03 |
| Highest `prcp` | 452 (45.2 mm), Sydney Airport, 2026-02-27 |
| First 5 rows (`:first`) | Alice Springs, 2026-02-01 to 2026-02-05. Highest `prcp` among them is 16 (2026-02-05); highest `tmax` is 401 (02-01) |
| First 8 rows (`:first:8`) | Lowest `tmin` is 217 (2026-02-07), below the first five rows' 221 |

`ghcn-au-counterfactual.sqlite` differs in one value: Alice Springs's `prcp` on 2026-02-05 is
**73** (7.3 mm) instead of 16, the highest `prcp` in the first five rows. 73 occurs nowhere in the
real slice.
