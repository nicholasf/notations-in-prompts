---
name: dataset
description: Describes the tables in a SQLite database and runs read-only queries on it - row counts, columns, foreign keys, column types and comments, sample rows, and the rows a SELECT returns. Use when the user writes a ds:{table}, ds:{table}:schema, ds:{table}:sample or ds:sql`{select}` notation, or asks what a table contains, what its columns mean, what its rows look like, or what a query returns.
metadata:
  notation-key: "ds"
  "ds:{table}": "row count, columns, foreign keys"
  "ds:{table}:schema": "each column's type, nullability and primary key, and its comment from the CREATE TABLE"
  "ds:{table}:sample": "the first 5 rows"
  "ds:sql`{select}`": "the query as run, and the rows it returns (at most 20)"
---

# dataset

Describes a SQLite database by introspection: nothing about any particular database is built
in. The database is set by the `DATASET_SKILL_DB` environment variable.

## Notation

A `<skill-notation skill="dataset" key="ds">` block after the user's prompt is the expanded
form of a `ds:...` notation they typed: the table it refers to, already looked up. Use it directly to
answer. An `<error>` in place of `<expanded>` means the notation could not be resolved: say so,
and offer the suggestions it gives; do not guess what the table contains.

| Notation | Expanded form |
|---|---|
| `ds:{table}` | row count, columns, foreign keys |
| `ds:{table}:schema` | each column's type, nullability and primary key, and its comment from the `CREATE TABLE` (where units and encodings are stated) |
| `ds:{table}:sample` | the first 5 rows |
| ``ds:sql`{select}` `` | the query as run, and the rows it returns (at most 20) |

Views are described like tables. Table names match case-insensitively.

A backslash before the key makes it a mention, not a use: `\ds:sales:sample` is someone talking
about the notation, and gets no block. Forms written with brace placeholders (`ds:{table}`,
``ds:sql`{select}` ``) are never resolved either.

`ds:sql` takes one `SELECT` (or `WITH ... SELECT`) in backticks straight after it, on one line:
``ds:sql`SELECT shop, amount FROM sales WHERE shop = 'AAA'` ``. The query
runs read-only, with a row limit and a time limit; a write, a second statement, a misspelt
column or a query that runs too long gives an `<error>` instead. Quote identifiers with double
quotes, not backticks. `sql` is reserved and never names a table.
