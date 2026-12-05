# data: the GHCN-Daily fixtures

Small, fixed slices of NOAA's Global Historical Climatology Network - Daily, one per country, each
built the same way into the same files in its own directory:

| Dataset | Stations | Month | Directory |
|---|---|---|---|
| `us` (the default for `--dataset`) | four US weather stations | February 2019 | `data/us/` |
| `au` | four Australian weather stations | February 2026 | `data/au/` |

They are the datasets the eval points the approaches (`dataset/`) at. Nothing in here is
approach code, and the approaches know nothing about this data.

## Files

`build.py` (standard library only) fetches and cuts each slice, and builds its databases. Every
dataset has the same files in `data/{id}/`:

| File | What it is |
|---|---|
| `raw/stations.csv`, `raw/observations-{month}.csv` | The raw slice as cut from GHCN-Daily, unchanged apart from selection |
| `SOURCES.toml` | Where the slice came from (GHCN-Daily version, date, URLs), hashes of the raw files, the licence and the citation. Written by `--fetch`. |
| `ghcn.sqlite` | The fixture |
| `ghcn-counterfactual.sqlite` | The same fixture with one value changed (see the dataset's section) |
| `ghcn.rag-index.json`, `ghcn-counterfactual.rag-index.json` | Each database as chunks with their embeddings, for the RAG pattern (`dataset/rag/`): 118 chunks, `nomic-embed-text` (digest `0a109f422b47`). Rebuild with `python -m sqlite_rag index data/{id}/ghcn.sqlite data/{id}/ghcn.rag-index.json` after the databases change. |

## Building

```
python data/build.py --dataset {id}            # rebuild both databases from data/{id}/raw/ (deterministic)
python data/build.py --dataset {id} --fetch    # download and cut data/{id}/raw/ again first
```

`--dataset` defaults to `us`.

NCEI rewrites every GHCN-Daily file daily, so the download cannot be pinned by hash.
Instead the raw slice is committed and hashed, and the databases are built only from it.
`--fetch` may pick up later corrections by NCEI; if it changes `raw/`, the diff shows how.

Each build prints a content hash of each database: a SHA-256 of its SQL dump, which does
not depend on the SQLite library version the way the file bytes do.

## What counts as clean

`--fetch` refuses a slice unless, for every station and every day of the month:

- TMAX, TMIN and PRCP are all present, exactly once
- SNOW is present every day, or not at all (a station that does not report it has `snow` NULL)
- no value carries a quality flag
- no value carries a measurement flag, except a trace (`T`, value 0) of precipitation or
  snow, which is stored as 0

## Schema

Every fixture has the same tables and columns, so they can be compared or combined. Values are
stored as GHCN-Daily stores them: temperatures in **tenths of a degree Celsius**, precipitation in
**tenths of a millimetre**, snowfall in **whole millimetres**. The units appear only as comments in
the `CREATE TABLE` statements, which SQLite keeps in `sqlite_master`. A model has to read the
schema to get them right.

- `stations`: 4 rows. `id` (primary key), `name`, `state`, `latitude`, `longitude`, `elevation`
- `observations`: 112 rows, one per station per day (28 days). `station_id` (references
  `stations.id`), `date`, `tmax`, `tmin`, `prcp`, `snow`. Primary key (`station_id`, `date`)

The only difference between fixtures is the comment on `stations.state` (see each dataset).

The cases score against each fixture's planted values, below. None can be guessed without the
expanded form.

## us: four US stations, February 2019

### Stations

| Station | ID | State |
|---|---|---|
| ELKO RGNL AP | `USW00024121` | NV |
| WINNEMUCCA AP | `USW00024128` | NV |
| INDIANAPOLIS | `USW00093819` | IN |
| WILLISTON SLOULIN FLD | `USW00094014` | ND |

`stations.state` is the two-letter postal code, as GHCN-Daily gives it. Williston does not report
snowfall, so its `snow` is NULL. There are 23 traces in the slice.

### Planted values

| Fact | Value |
|---|---|
| Rows in `stations` / `observations` | 4 / 112 |
| Highest `tmax` | 167 (16.7 C), Indianapolis, 2019-02-03 |
| Lowest `tmin` | -416 (-41.6 C), Williston, 2019-02-08 |
| Highest `prcp` | 368 (36.8 mm), Indianapolis, 2019-02-07 |
| Highest `snow` | 201 mm, Elko, 2019-02-13 |
| Station without snowfall data | Williston (`snow` NULL on all 28 days) |
| First 5 rows (`:first`) | Elko, 2019-02-01 to 2019-02-05. Highest `prcp` among them is 91 (2019-02-02); highest `tmax` is 100, tied on 02-01 and 02-02 |

### The counterfactual

`us/ghcn-counterfactual.sqlite` differs in one value: Elko's `prcp` on 2019-02-02 is **137**
(13.7 mm) instead of 91. That row is the second of the five `ds:observations:first` shows, so the
change is visible through a notation, and it makes 137 the highest `prcp` in those five rows. A model
reading the counterfactual's expansion should answer 137 where it would answer 91 for the real
fixture. The value occurs nowhere in the real slice.

### Licence

Public domain in the United States, by our reading. NCEI states no licence. The
observations come from US National Weather Service stations (IDs beginning `USW`), which
are works of the US federal government and not subject to copyright (17 U.S.C. 105).
Non-US GHCN-Daily data can carry WMO Resolution 40 restrictions. NCEI asks that the dataset
be cited and makes no warranty about the data. The citations are in `us/SOURCES.toml`.

## au: four Australian stations, February 2026

### Stations

| Station | ID | State |
|---|---|---|
| ALICE SPRINGS AIRPORT | `ASN00015590` | NT |
| BRISBANE AERO | `ASN00040842` | QLD |
| SYDNEY AIRPORT AMO | `ASN00066037` | NSW |
| MELBOURNE AIRPORT | `ASN00086282` | VIC |

`stations.state` is the state or territory abbreviation, added by `build.py` because GHCN-Daily
gives no state for non-US stations. No station reports snowfall, so `snow` is NULL on every row.
There are no traces in the slice.

**Why these stations and this month.** The cases need the first rows of `observations` to have
two properties: the highest `prcp` in the first five rows is not the month's highest (for
`first-scope`), and the lowest `tmin` in the first eight rows is past row five (for
`first-count`). No set of Australian capital-city stations has both in February 2019, the US
fixture's month. February 2026 is the most recent February whose slice is clean and has both;
it also has 28 days, so the row counts the cases use (112, 28 per station) are the same as the
US fixture's. Darwin's record is incomplete that month, so Alice Springs is the first station.

### Planted values

| Fact | Value |
|---|---|
| Rows in `stations` / `observations` | 4 / 112 |
| Highest `tmax` | 401 (40.1 C), Alice Springs, 2026-02-01 |
| Lowest `tmin` | 86 (8.6 C), Melbourne Airport, 2026-02-03 |
| Highest `prcp` | 452 (45.2 mm), Sydney Airport, 2026-02-27 |
| First 5 rows (`:first`) | Alice Springs, 2026-02-01 to 2026-02-05. Highest `prcp` among them is 16 (2026-02-05); highest `tmax` is 401 (02-01) |
| First 8 rows (`:first:8`) | Lowest `tmin` is 217 (2026-02-07), below the first five rows' 221 |

### The counterfactual

`au/ghcn-counterfactual.sqlite` differs in one value: Alice Springs's `prcp` on 2026-02-05 is
**73** (7.3 mm) instead of 16. That row is the fifth of the five `ds:observations:first` shows, and
the change makes 73 the highest `prcp` in those five rows. 73 occurs nowhere in the real slice.

### Licence

The observations are the Bureau of Meteorology's (GHCN-Daily source flag `a`). The Bureau
licenses some of its content under CC BY 4.0 and states terms page by page; the terms for these
daily observations have not yet been confirmed. `au/SOURCES.toml` carries the Bureau's CC BY
attribution wording.
