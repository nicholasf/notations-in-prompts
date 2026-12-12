Written by hand (22 November 2026; rewritten for both datasets 6 December 2026) from the
generated tables in [SUMMARY-us.md](SUMMARY-us.md) and [SUMMARY-au.md](SUMMARY-au.md), which are
the source for every number. `eval/summarise.py` puts this file into SUMMARY.md.

The project tests four ways of giving a model the data a notation such as `ds:observations:first`
refers to, on two datasets, with one local model (qwen3.8-27b) in two harnesses (pi and Claude
Code).

## The four notations

A notation is the key `ds`, a colon, then its payload. The parameters are the parts in braces.

| Notation | Parameters | Gives | Example |
|---|---|---|---|
| `ds:{table}` | `{table}`: a table or view name, any case (`stations`, `observations`) | Row count, columns, foreign keys | `ds:observations` |
| `ds:{table}:schema` | `{table}` | Each column's type, nullability and primary key, and its comment from the `CREATE TABLE` (where the units are) | `ds:observations:schema` |
| `ds:{table}:first:{n}` | `{table}`; `{n}`: optional, a count from 1 to 20, default 5 | The first n rows, in table order, and the table's row count | `ds:observations:first` (5 rows), `ds:observations:first:7` |
| ``ds:sql`{select}` `` | `{select}`: one `SELECT` (or `WITH … SELECT`) in backticks, on one line | The query as run and the rows it returns, at most 20; it says when there are more | ``ds:sql`SELECT date, prcp FROM observations WHERE prcp > 100` `` |

- **Errors:** a notation that can't be resolved gives an error, with suggestions written as
  notations, in place of the expanded form. That covers an unknown table, a count outside 1–20, an
  aspect other than `schema` or `first`, a query that writes, holds two statements, names an
  unknown column, or runs longer than 2 seconds. `ds:sql` runs read-only.
- **Mentions:** a backslash before the key, as in `\ds:observations:first`, makes it a mention:
  nothing is looked up. A form written with braces, like `ds:{table}`, is never resolved either.

Full descriptions: [`dataset/skill/SKILL.md`](dataset/skill/SKILL.md#notation), and the resolver,
[`sqlite_backend.py`](dataset/skill/src/dataset_skill/sqlite_backend.py).

## The four approaches

| Name | How the notation is handled | Harnesses |
|---|---|---|
| **Skill** | A hook resolves the notation before the model runs and adds a `<notation>` block holding the expanded form; a `<notation-key>` declaration at session start lists the forms | pi, Claude Code |
| **Tool** | The model sees `ds:…` and calls a native `sqlite_resolve` tool itself | pi |
| **MCP** | The same as Tool, but the tool comes from an MCP server | pi, Claude Code |
| **RAG** | No resolution at all: the 5 database chunks most similar to the message are added. The counterpoint | pi, Claude Code |

## The datasets

Both are slices of the [Global Historical Climatology Network – Daily (GHCN-Daily)](https://www.ncei.noaa.gov/access/metadata/landing-page/bin/iso?id=gov.noaa.ncdc:C00861),
published by NOAA's National Centers for Environmental Information: daily weather observations
from four stations over one February, in one small SQLite database each. They have the same tables
and columns (`stations`, 4 rows; `observations`, 112 rows), so the same cases run on both.

| Dataset | Stations | Month | Files | Details and full tables |
|---|---|---|---|---|
| **US** | Elko and Winnemucca (Nevada), Indianapolis (Indiana), Williston (North Dakota) | February 2019 | [`data/us/`](data/us/) | [SUMMARY-us.md](SUMMARY-us.md) |
| **Australia** | Alice Springs (Northern Territory), Brisbane (Queensland), Sydney (New South Wales), Melbourne (Victoria) | February 2026 | [`data/au/`](data/au/) | [SUMMARY-au.md](SUMMARY-au.md) |

The US dataset came first, and everything was developed on it. The Australian one (`--dataset au`)
asks whether the results hold on data the model has even less chance of having seen. Its cases are
the US cases one for one, on its own values; the cases, approaches, harnesses, model (the same
digest) and settings are otherwise the same.

## The evals

| Eval | What it asks |
|---|---|
| **Single turn** | All 18 cases, each as the first message of a session |
| **Error cases** | The 3 cases in the error group, as single turn: the answer must report the error, not guess |
| **Sessions** | The 18 cases asked at turn 10, 25 or 50 of a *typical* session (a few notations) or a *heavy* one (124 notations, about 55k tokens): the context-rot test |
| **Stale** | Sessions only, 4 cases: a question is answered early, the data changes, and the question (or, in one case, a different question about the same rows) is asked again. The answer must follow the new value |
| **Recall** | Sessions only: a value shown 47 turns earlier, asked about without repeating the notation |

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

## Results (qwen3.8-27b, pass rate)

Where a cell gives a range, the two ends are pi and Claude Code.

| | Dataset | Single turn | Error cases | Sessions | Stale | Recall |
|---|---|---|---|---|---|---|
| **Skill** | US | 99.4–99.7% | 98% | 99.5–99.8% | 100% | 100% |
| | Australia | 99.4–99.7% | 97–98% | 99.5–99.6% | 100% | 100% |
| **Tool** | US | 84% | 3% | 93% | 77% | 100% |
| | Australia | 86% | 15% | 93% | 77% | 100% |
| **MCP** | US | 83–84% | 0–7% | 91–93% | 62–65% | 100% |
| | Australia | 85% | 12% | 93–94% | 68–70% | 100% |
| **RAG** | US | 20–32% | – | not run | not run | not run |
| | Australia | 22–29% | – | not run | not run | not run |

1. **Single turn:** Tool and MCP read data as well as the Skill does. All of their shortfall is in the error cases (on the Australian data, 300/300 each in pi and 298/300 for MCP in Claude Code on the other cases).
2. **Error cases:** with a tool, the model repairs the bad notation and answers, instead of reporting the error. The Skill's instruction line on each tool result lifts error reporting from 0–7% to 62% (Tool) and 60% (MCP) in pi, but only to 32% for MCP in Claude Code (Australia: 67%, 65% and 40%). When it still fails, the model calls the tool again with a corrected notation. The line explains part of the gap; the rest seems to come from the model making the call itself. The 15 other cases stayed at 100%.
3. **Sessions:** no context rot up to about 55k tokens (turn 50 of a heavy session), in any approach, on either dataset.
4. **Stale:** with a tool, the model often reuses the earlier result instead of calling the tool again: every one of the 231 US failures made no call, and 230 gave the old value; every one of the 206 Australian failures made no call. It is worst when the second question differs from the first (US: Tool 60%, MCP 38–42%). The Skill resolves fresh on every message (480/480 on each dataset).
5. **Recall:** every approach finds the old value.
6. **RAG:** retrieval finds text that resembles the question, not what the notation refers to: a counterpoint, not a competitor.

**The US results hold on the Australian data.** Every approach lands within a few points of its
US score, in every eval, and the order of the approaches is the same. The error cases are the one
place the two differ by more than a few points: Tool and MCP report the error a little more often
on the Australian data (12–15% against 0–7%), still far below the Skill.
