# sqlite tool

The **tool pattern** for the `ds` notation: one tool, `sqlite_resolve`, that the model calls to
resolve a notation it finds in the user's message. There is no skill and nothing is added to
the context. The tool's description is all the model is told: the notation's forms, what each
returns, and when to call it.

```
user:       What is the largest amount in ds:sales:first:3?
model:      sqlite_resolve({"notation": "ds:sales:first:3"})
tool:       First 3 rows of table sales (of 7): ...
model:      The largest amount is 900, in row 3.
```

Compare the skill pattern, where the harness resolves the notation and adds its
expanded form before the model runs, and the model never makes a call.

## The tool

| | |
|---|---|
| name | `sqlite_resolve` |
| parameters | `notation`: one notation exactly as the user wrote it |
| returns | the expanded form, or why the notation could not be resolved, with suggestions written as notations |

The description lists the forms:

| Notation | Returns |
|---|---|
| `ds:{table}` | row count, columns, foreign keys |
| `ds:{table}:schema` | each column's type, nullability and primary key, and its comment from the `CREATE TABLE` |
| `ds:{table}:first` | the first 5 rows, in table order |
| `ds:{table}:first:{n}` | the first n rows, in table order (n from 1 to 20) |
| ``ds:sql`{select}` `` | the query as run, and the rows it returns (at most 20), read-only |

and says to call the tool once per notation, passing it exactly, and not for a notation escaped
with a backslash (`\ds:...`), which is a mention. `python -m sqlite_tool definition` prints the
definition as JSON; it is defined in `src/sqlite_tool/definition.py`.

The tool reads any SQLite file, by introspection, read-only. It knows nothing about a particular
database.

## Layout

```
harnesses/pi/sqlite-tool.ts   pi extension: registers the tool, runs the CLI on each call
src/sqlite_tool/
  definition.py               the tool's name, description and parameters
  notation.py                 checks the one notation passed and gives its payload
  sqlite_backend.py           resolves a payload against the SQLite file
  resolve.py                  what a call returns: Result(ok, text)
  __main__.py                 python -m sqlite_tool resolve <notation> | definition
tests/
```

Standard library only. Nothing here is shared with the skill or the MCP pattern: each pattern
has its own code, so it can be read and changed on its own.

## Installing (pi)

Symlink `harnesses/pi/sqlite-tool.ts` into pi's extensions directory, set `SQLITE_TOOL_DB` to
the SQLite file in the environment pi runs in, and run `/reload`. `SQLITE_TOOL_HOME` overrides
where the extension finds this directory (by default, two levels above the extension file,
following the symlink).

By hand:

```
SQLITE_TOOL_DB=your.sqlite PYTHONPATH=src python3 -m sqlite_tool resolve 'ds:sales:first:3'
```
