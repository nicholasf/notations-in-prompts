# data: the GHCN-Daily fixture

A small, fixed slice of NOAA's Global Historical Climatology Network - Daily: four US
weather stations over February 2019. It is the dataset the eval points the skill (`dataset/skill/`) at.
Nothing in here is skill code, and the skill knows nothing about this data.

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
