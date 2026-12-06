## The dataset

Written by hand. `eval/summarise.py` puts this file at the top of SUMMARY-us.md, above the
generated tables for the US dataset. [SUMMARY.md](SUMMARY.md) has the notations, the
approaches, the evals and the results across both datasets.

Four US weather stations over February 2019, a public-domain slice of NOAA NCEI's
[Global Historical Climatology Network – Daily (GHCN-Daily)](https://www.ncei.noaa.gov/access/metadata/landing-page/bin/iso?id=gov.noaa.ncdc:C00861),
version 3.35-upd-2026111117, downloaded on 14 November 2026. It was the first dataset, where
everything was developed; the scripts select it with `--dataset us`. NCEI rewrites these files every day, so a
download today may differ slightly from ours.

Its files are in [`data/us/`](data/us/), its cases, sessions and recorded contexts in
[`eval/us/`](eval/us/), and its results in [`results/us/`](results/us/). The other dataset has
the same files in its own directories.

### Stations

| Station | ID | Town | State | Official file |
|---|---|---|---|---|
| Elko Regional Airport | `USW00024121` | Elko | Nevada (NV) | [USW00024121.csv.gz](https://www.ncei.noaa.gov/pub/data/ghcn/daily/by_station/USW00024121.csv.gz) |
| Winnemucca Airport | `USW00024128` | Winnemucca | Nevada (NV) | [USW00024128.csv.gz](https://www.ncei.noaa.gov/pub/data/ghcn/daily/by_station/USW00024128.csv.gz) |
| Indianapolis | `USW00093819` | Indianapolis | Indiana (IN) | [USW00093819.csv.gz](https://www.ncei.noaa.gov/pub/data/ghcn/daily/by_station/USW00093819.csv.gz) |
| Williston Sloulin Field | `USW00094014` | Williston | North Dakota (ND) | [USW00094014.csv.gz](https://www.ncei.noaa.gov/pub/data/ghcn/daily/by_station/USW00094014.csv.gz) |

`stations.state` holds the two-letter code (`NV`), as GHCN-Daily gives it.

### Files

| File | What it is |
|---|---|
| [`data/us/raw/stations.csv`](data/us/raw/stations.csv), [`data/us/raw/observations-2019-02.csv`](data/us/raw/observations-2019-02.csv) | The slice as cut from the official files, unchanged apart from selection |
| [`data/us/SOURCES.toml`](data/us/SOURCES.toml) | The URLs, the version, the download date, hashes of the raw files, the licence and the citation |
| [`data/us/ghcn.sqlite`](data/us/ghcn.sqlite) | The database the cases use, built by `python data/build.py --dataset us` |
| [`data/us/ghcn-counterfactual.sqlite`](data/us/ghcn-counterfactual.sqlite) | The same database with one value changed (below) |
| [`data/us/ghcn.rag-index.json`](data/us/ghcn.rag-index.json), [`data/us/ghcn-counterfactual.rag-index.json`](data/us/ghcn-counterfactual.rag-index.json) | The RAG approach's indexes of the two databases (118 chunks each) |

### Tables

| Table | Rows | Columns |
|---|---|---|
| `stations` | 4 | `id`, `name`, `state`, `latitude`, `longitude`, `elevation` |
| `observations` | 112 (4 stations × 28 days) | `station_id` (→ `stations.id`), `date`, `tmax`, `tmin`, `prcp`, `snow` |

- **The values are stored as GHCN-Daily stores them:** temperatures in tenths of a degree Celsius,
  precipitation in tenths of a millimetre, and snowfall in whole millimetres. The units appear only
  as comments in the schema, so a model has to read the schema to get them right.
- **Williston doesn't report snowfall,** so its `snow` is NULL.

### The counterfactual

[`data/us/ghcn-counterfactual.sqlite`](data/us/ghcn-counterfactual.sqlite) differs in one value:
Elko's precipitation on 2019-02-02 is 137 instead of 91, the second of the rows
`ds:observations:first` shows. The provenance and stale cases use it to check that the answer follows the
data shown, not what the model remembers or expects.

### Licence

The observations are from US National Weather Service stations, works of the US federal
government and not subject to copyright. NCEI asks that the dataset be cited
([doi:10.7289/V5D21VHZ](https://doi.org/10.7289/V5D21VHZ)). [`data/README.md`](data/README.md) has the provenance, the cleaning rules and the
licence in full.
