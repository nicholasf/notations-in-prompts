## The dataset

Written by hand. `eval/summarise.py` puts this file at the top of SUMMARY-us.md, above the
generated tables for the US dataset. [SUMMARY.md](SUMMARY.md) has the approaches, the evals and
the results across both datasets.

Every case points at one small SQLite database: a public-domain slice of the
[Global Historical Climatology Network – Daily (GHCN-Daily)](https://www.ncei.noaa.gov/access/metadata/landing-page/bin/iso?id=gov.noaa.ncdc:C00861),
published by the US National Oceanic and Atmospheric Administration's National Centers for
Environmental Information (NOAA NCEI). It holds daily weather observations from four US weather
stations over February 2019. The version used was 3.35-upd-2026111117, downloaded on 14 November 2026.

**The official data**, as downloaded:

- [the GHCN-Daily landing page](https://www.ncei.noaa.gov/access/metadata/landing-page/bin/iso?id=gov.noaa.ncdc:C00861):
  the description, the licence terms and the citation ([doi:10.7289/V5D21VHZ](https://doi.org/10.7289/V5D21VHZ));
- [the download directory](https://www.ncei.noaa.gov/pub/data/ghcn/daily/), with
  [the station list](https://www.ncei.noaa.gov/pub/data/ghcn/daily/ghcnd-stations.txt) and
  [the version file](https://www.ncei.noaa.gov/pub/data/ghcn/daily/ghcnd-version.txt);
- one file per station, linked in the table below.

NCEI rewrites these files every day, so a download today may differ slightly from ours.

| Station | ID | State | Official file |
|---|---|---|---|
| Elko Regional Airport | `USW00024121` | Nevada (NV) | [USW00024121.csv.gz](https://www.ncei.noaa.gov/pub/data/ghcn/daily/by_station/USW00024121.csv.gz) |
| Winnemucca Airport | `USW00024128` | Nevada (NV) | [USW00024128.csv.gz](https://www.ncei.noaa.gov/pub/data/ghcn/daily/by_station/USW00024128.csv.gz) |
| Indianapolis | `USW00093819` | Indiana (IN) | [USW00093819.csv.gz](https://www.ncei.noaa.gov/pub/data/ghcn/daily/by_station/USW00093819.csv.gz) |
| Williston Sloulin Field | `USW00094014` | North Dakota (ND) | [USW00094014.csv.gz](https://www.ncei.noaa.gov/pub/data/ghcn/daily/by_station/USW00094014.csv.gz) |

The database stores the two-letter code (`NV`) in `stations.state`, as GHCN-Daily does.

**The data in this repository:**

| File | What it is |
|---|---|
| [`data/raw/stations.csv`](data/raw/stations.csv), [`data/raw/observations-2019-02.csv`](data/raw/observations-2019-02.csv) | The slice as cut from the official files, unchanged apart from selection |
| [`data/SOURCES.toml`](data/SOURCES.toml) | The URLs, the version, the download date, hashes of the raw files, the licence and the citation |
| [`data/build.py`](data/build.py) | Downloads and cuts the slice, and builds the databases from it |
| [`data/ghcn.sqlite`](data/ghcn.sqlite) | The database the cases use |
| [`data/ghcn-counterfactual.sqlite`](data/ghcn-counterfactual.sqlite) | The same database with one value changed (see below) |
| [`data/README.md`](data/README.md) | The provenance, the cleaning rules and the licence in full |

| Table | Rows | Columns |
|---|---|---|
| `stations` | 4 | `id`, `name`, `state`, `latitude`, `longitude`, `elevation` |
| `observations` | 112 (4 stations × 28 days) | `station_id` (→ `stations.id`), `date`, `tmax`, `tmin`, `prcp`, `snow` |

- **The values are stored as GHCN-Daily stores them:** temperatures in tenths of a degree Celsius,
  precipitation in tenths of a millimetre, and snowfall in whole millimetres. The units appear only
  as comments in the schema, so a model has to read the schema to get them right.
- **Williston doesn't report snowfall,** so its `snow` is NULL.
- **A second database, [`data/ghcn-counterfactual.sqlite`](data/ghcn-counterfactual.sqlite),** differs from the first in one value:
  Elko's precipitation on 2019-02-02 is 137 instead of 91. The provenance and stale cases use it to
  check that the answer follows the data shown, not what the model remembers or expects.

The notation forms (the `ds` key) that address it:

| Form | Expands to |
|---|---|
| `ds:{table}` | row count, columns, foreign keys |
| `ds:{table}:schema` | each column's type, nullability and primary key, and its comment (where the units are) |
| `ds:{table}:first` | the first 5 rows |
| `ds:{table}:first:{n}` | the first n rows (n from 1 to 20) |
| ``ds:sql`{select}` `` | the query as run, and the rows it returns (at most 20) |

The data is real but small and fixed, so every answer can be checked exactly.
