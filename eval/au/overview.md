## The dataset

Written by hand. `eval/summarise.py` puts this file at the top of SUMMARY-au.md, above the
generated tables for the Australian dataset. [SUMMARY.md](SUMMARY.md) has the notations, the
approaches, the evals and the results across both datasets.

Four Australian weather stations over February 2026, cut from the same
[GHCN-Daily](https://www.ncei.noaa.gov/access/metadata/landing-page/bin/iso?id=gov.noaa.ncdc:C00861)
files by the same rules, version 3.35-upd-2026112318, downloaded on 26 November 2026
(`--dataset au`). It asks whether the US results hold on data the model has even less chance of
having seen. February 2026 is the most recent February whose slice is clean and whose first rows
suit the cases (`data/README.md` says why).

Its files are in [`data/au/`](data/au/), its cases, sessions and recorded contexts in
[`eval/au/`](eval/au/), and its results in [`results/au/`](results/au/). The other dataset has
the same files in its own directories.

### Stations

| Station | ID | Town | State | Official file |
|---|---|---|---|---|
| Alice Springs Airport | `ASN00015590` | Alice Springs | Northern Territory (NT) | [ASN00015590.csv.gz](https://www.ncei.noaa.gov/pub/data/ghcn/daily/by_station/ASN00015590.csv.gz) |
| Brisbane Aero | `ASN00040842` | Brisbane | Queensland (QLD) | [ASN00040842.csv.gz](https://www.ncei.noaa.gov/pub/data/ghcn/daily/by_station/ASN00040842.csv.gz) |
| Sydney Airport AMO | `ASN00066037` | Sydney | New South Wales (NSW) | [ASN00066037.csv.gz](https://www.ncei.noaa.gov/pub/data/ghcn/daily/by_station/ASN00066037.csv.gz) |
| Melbourne Airport | `ASN00086282` | Melbourne | Victoria (VIC) | [ASN00086282.csv.gz](https://www.ncei.noaa.gov/pub/data/ghcn/daily/by_station/ASN00086282.csv.gz) |

`stations.state` holds the abbreviation (`NT`), added by `data/build.py` because GHCN-Daily gives no state for non-US stations.

### Files

| File | What it is |
|---|---|
| [`data/au/raw/stations.csv`](data/au/raw/stations.csv), [`data/au/raw/observations-2026-02.csv`](data/au/raw/observations-2026-02.csv) | The slice as cut from the official files, unchanged apart from selection |
| [`data/au/SOURCES.toml`](data/au/SOURCES.toml) | The URLs, the version, the download date, hashes of the raw files, the licence and the citation |
| [`data/au/ghcn.sqlite`](data/au/ghcn.sqlite) | The database the cases use, built by `python data/build.py --dataset au` |
| [`data/au/ghcn-counterfactual.sqlite`](data/au/ghcn-counterfactual.sqlite) | The same database with one value changed (below) |
| [`data/au/ghcn.rag-index.json`](data/au/ghcn.rag-index.json), [`data/au/ghcn-counterfactual.rag-index.json`](data/au/ghcn-counterfactual.rag-index.json) | The RAG approach's indexes of the two databases (118 chunks each) |

### Tables

| Table | Rows | Columns |
|---|---|---|
| `stations` | 4 | `id`, `name`, `state`, `latitude`, `longitude`, `elevation` |
| `observations` | 112 (4 stations × 28 days) | `station_id` (→ `stations.id`), `date`, `tmax`, `tmin`, `prcp`, `snow` |

- **The values are stored as GHCN-Daily stores them:** temperatures in tenths of a degree Celsius,
  precipitation in tenths of a millimetre, and snowfall in whole millimetres. The units appear only
  as comments in the schema, so a model has to read the schema to get them right.
- **No station reports snowfall,** so `snow` is NULL on every row, and the `recall` case asks
  about a temperature instead.

### The counterfactual

[`data/au/ghcn-counterfactual.sqlite`](data/au/ghcn-counterfactual.sqlite) differs in one value:
Alice Springs' precipitation on 2026-02-05 is 73 instead of 16, the fifth of the rows
`ds:observations:first` shows. The provenance and stale cases use it to check that the answer follows the
data shown, not what the model remembers or expects.

### Licence

The observations are the Bureau of Meteorology's. The Bureau licenses some of its content under
CC BY 4.0, but the terms for these daily observations are not yet confirmed
([`data/au/SOURCES.toml`](data/au/SOURCES.toml) carries the Bureau's attribution wording). [`data/README.md`](data/README.md) has the provenance, the cleaning rules and the
licence in full.
