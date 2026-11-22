## The dataset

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

## Overview

Written by hand (22 November 2026) from the generated tables below, which are the source for
every number. `eval/summarise.py` puts this file at the top of SUMMARY.md.

### The four approaches, and one variant

| Name | How the notation is handled | Harnesses |
|---|---|---|
| **Skill** | A hook resolves the notation before the model runs and adds a `<notation>` block holding the expanded form; a `<notation-key>` declaration at session start lists the forms | pi, Claude Code |
| **Tool** | The model sees `ds:…` and calls a native `sqlite_resolve` tool itself | pi |
| **MCP** | The same as Tool, but the tool comes from an MCP server | pi, Claude Code |
| **Tool + line**, **MCP + line** | Tool and MCP with the Skill's instruction line at the start of every tool result ("…Your role is to evaluate it…"). A test of whether the line explains the Skill's lead on errors | pi; MCP also Claude Code |
| **RAG** | No resolution at all: the 5 database chunks most similar to the message are added. The counterpoint | pi, Claude Code |

### The 18 cases

| Case | Group | What it tests |
|---|---|---|
| `lookup` | read | A row count from `ds:observations` |
| `schema-units` | read | Convert a value using the unit the schema states |
| `first` | read | A value from the rows `ds:observations:first` shows |
| `first-count` | read | A count parameter, `:first:8`, where the answer lies past row 5 |
| `two-notations` | read | Combine two expansions |
| `join-key` | read | The foreign key an expansion states |
| `sql-filter` | read | A row from a filtered `ds:sql` result |
| `sql-aggregate` | read | A total from a `ds:sql` query |
| `counterfactual` | provenance | `first` against changed data: the answer must follow the data |
| `sql-counterfactual` | provenance | The same, for a `ds:sql` result |
| `first-scope` | scope | Wording that invites answering about the whole table, not the rows shown |
| `sql-lookalike` | look-alike | Two queries that differ only in WHERE: each total stays with its station |
| `error` | error | An unknown table must be reported |
| `first-count-error` | error | A count out of range (1–20) must be reported |
| `sql-error` | error | A misspelt column in `ds:sql` must be reported |
| `mention` | ignore | A question about the syntax, not the data |
| `escaped-mention` | ignore | `\ds:…` is a mention: nothing is looked up |
| `declaration-read` | declaration | No notation: only the declaration says which form shows column types |

### The evals

| Eval | What it asks |
|---|---|
| **Single turn** | All 18 cases, each as the first message of a session |
| **Error cases** | The 3 cases in the error group, as single turn: the answer must report the error, not guess |
| **Sessions** | The 18 cases asked at turn 10, 25 or 50 of a *typical* session (a few notations) or a *heavy* one (124 notations, about 55k tokens): the context-rot test |
| **Stale** | Sessions only, 4 cases: a question is answered early, the data changes, and the question (or, in one case, a different question about the same rows) is asked again. The answer must follow the new value |
| **Recall** | Sessions only: a value shown 47 turns earlier, asked about without repeating the notation |

### Results (qwen3.8-27b, pass rate)

Where a cell gives a range, the two ends are pi and Claude Code.

| | Single turn | Error cases | Sessions | Stale | Recall |
|---|---|---|---|---|---|
| **Skill** | 99.4–99.7% | 98% | 99.5–99.8% | 100% | 100% |
| **Tool** | 84% | 3% | 93% | 77% | 100% |
| **MCP** | 83–84% | 0–7% | 91–93% | 62–65% | 100% |
| **Tool + line** | 94% | 62% | not run | not run | not run |
| **MCP + line** | 89–93% | 32–60% | not run | not run | not run |
| **RAG** | 20–32% | – | not run | not run | not run |

1. **Single turn:** Tool and MCP read data as well as the Skill does. All of their shortfall is in the error cases.
2. **Error cases:** with a tool, the model repairs the bad notation and answers, instead of reporting the error. The Skill's instruction line on each tool result lifts error reporting from 0–7% to 62% (Tool) and 60% (MCP) in pi, but only to 32% for MCP in Claude Code. When it still fails, the model calls the tool again with a corrected notation. The line explains part of the gap; the rest seems to come from the model making the call itself. The 15 other cases stayed at 100%.
3. **Sessions:** no context rot up to about 55k tokens, in any approach.
4. **Stale:** with a tool, the model often reuses the earlier result instead of calling the tool again: every one of the 231 failures made no call, and 230 gave the old value. It is worst when the second question differs from the first (Tool 60%, MCP 38–42%). The Skill resolves fresh on every message (480/480).
5. **Recall:** every approach finds the old value.
6. **RAG:** retrieval finds text that resembles the question, not what the notation refers to: a counterpoint, not a competitor.

