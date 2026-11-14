---
name: dataset
description: Describes the tables in a SQLite database - row counts, columns, foreign keys, column types and comments, and sample rows. Use when the user writes a ds:<table> notation, or asks what a table contains, what its columns mean, or what its rows look like.
metadata:
  notation-key: "ds"
---

# dataset

Describes a SQLite database by introspection: nothing about any particular database is built
in. The database is set by the `DATASET_SKILL_DB` environment variable.

## Notation

A `<skill-notation skill="dataset">` block after the user's prompt is the expanded form of a
`ds:...` notation they typed: the table it refers to, already looked up. Use it directly to
answer. An `<error>` in place of `<expanded>` means the notation could not be resolved: say so,
and offer the suggestions it gives; do not guess what the table contains.

| Notation | Expanded form |
|---|---|
| `ds:<table>` | row count, columns, foreign keys |
| `ds:<table>:schema` | each column's type, nullability and primary key, and its comment from the `CREATE TABLE` (where units and encodings are stated) |
| `ds:<table>:sample` | the first 5 rows |

Views are described like tables. Table names match case-insensitively.
