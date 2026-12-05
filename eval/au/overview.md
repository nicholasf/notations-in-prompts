## The dataset

Written by hand. `eval/summarise.py` puts this file at the top of SUMMARY-au.md, above the
generated tables for the Australian dataset. [SUMMARY.md](SUMMARY.md) has the approaches, the
evals and the results across both datasets, with the US numbers beside these.

The Australian fixture, [`data/ghcn-au.sqlite`](data/ghcn-au.sqlite), is cut from the same
GHCN-Daily files by the same rules (`python data/build.py --dataset au`): four Australian stations
over February 2026, version 3.35-upd-2026112318. It has the same tables and columns, so the two
can be compared or combined, and the same row counts (112, 28 per station).

| Station | ID | State | Official file |
|---|---|---|---|
| Alice Springs Airport | `ASN00015590` | Northern Territory (NT) | [ASN00015590.csv.gz](https://www.ncei.noaa.gov/pub/data/ghcn/daily/by_station/ASN00015590.csv.gz) |
| Brisbane Aero | `ASN00040842` | Queensland (QLD) | [ASN00040842.csv.gz](https://www.ncei.noaa.gov/pub/data/ghcn/daily/by_station/ASN00040842.csv.gz) |
| Sydney Airport AMO | `ASN00066037` | New South Wales (NSW) | [ASN00066037.csv.gz](https://www.ncei.noaa.gov/pub/data/ghcn/daily/by_station/ASN00066037.csv.gz) |
| Melbourne Airport | `ASN00086282` | Victoria (VIC) | [ASN00086282.csv.gz](https://www.ncei.noaa.gov/pub/data/ghcn/daily/by_station/ASN00086282.csv.gz) |

- **`stations.state`** is added by `build.py`, since GHCN-Daily gives no state for non-US stations.
- **No station reports snowfall,** so `snow` is NULL on every row, and the `recall` case asks
  about a temperature instead.
- **The observations are the Bureau of Meteorology's;** the licence terms for them are not yet
  confirmed ([`data/SOURCES-au.toml`](data/SOURCES-au.toml)).

[`data/README.md`](data/README.md) has why these stations and this month, and the files.

**The counterfactual,** [`data/ghcn-au-counterfactual.sqlite`](data/ghcn-au-counterfactual.sqlite),
differs from the fixture in one value: Alice Springs' precipitation on 2026-02-05 is 73 instead of
16, in the fifth of the rows `ds:observations:first` shows. The provenance and stale cases use it
as the US cases use theirs.
