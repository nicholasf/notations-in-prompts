"""Resolves a notation's payload against any SQLite database, by introspection only.

The tool pattern's own copy: nothing here is imported from the skill or the MCP pattern.

Handles, for each table or view whose name is an identifier:

    {table}           row count, columns, foreign keys
    {table}:schema    each column's type, nullability and primary key, plus its comment
    {table}:first     the first FIRST_ROWS rows, in table order
    {table}:first:{n} the first n rows (1 to MAX_FIRST_ROWS)

and query(sql) for a ds:sql notation: one SELECT (or WITH ... SELECT), at most QUERY_ROWS rows,
stopped after QUERY_SECONDS. Besides the read-only connection, an authorizer allows only reads
while the query runs, so a write, ATTACH or PRAGMA is refused rather than attempted. The name
`sql` is reserved for the notation and never names a table.

A column's comment is an SQL `--` comment on the same line as the column's definition in the
CREATE TABLE statement, which SQLite keeps verbatim in sqlite_master. That is where a database
can say what its values mean (units, encodings), so the schema shows them as written.

The database is opened read-only.
"""

from __future__ import annotations

import difflib
import re
import sqlite3
import time
from pathlib import Path
from urllib.parse import quote


class NotFound(Exception):
    """A payload that cannot be resolved. `message` is returned to the model as the error."""

    def __init__(self, message: str, suggestions: list[str] | None = None):
        super().__init__(message)
        self.message = message
        self.suggestions = suggestions or []

    def text(self) -> str:
        """The message, with suggestions if there are any."""
        if not self.suggestions:
            return self.message
        return f"{self.message} Did you mean: {', '.join(self.suggestions)}?"


FIRST_ROWS = 5
QUERY_ROWS = 20
MAX_FIRST_ROWS = QUERY_ROWS
QUERY_SECONDS = 2.0
RESERVED = {'sql'}
SELECT = re.compile(r'\s*(SELECT|WITH)\b', re.I)
ALLOWED = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
ASPECTS = ('schema', 'first')
FIRST = 'first'
IDENTIFIER = re.compile(r'[A-Za-z_][A-Za-z0-9_]*\Z')


def quote_identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def format_value(value: object) -> str:
    return 'NULL' if value is None else str(value)


def column_comments(create_sql: str | None, columns: list[str]) -> dict[str, str]:
    """Comments from `--` on the same line as each column's definition, keyed by column."""
    by_lower = {c.lower(): c for c in columns}
    comments: dict[str, str] = {}
    for line in (create_sql or '').splitlines():
        code, sep, comment = line.partition('--')
        if not sep:
            continue
        code = re.sub(r'^\s*(CREATE\s+TABLE\s+\S+\s*\()?', '', code, flags=re.I)
        first = re.match(r'\s*["`\[]?([^\s"`\]]+)', code)
        column = first and by_lower.get(first.group(1).lower())
        if column and column not in comments and comment.strip():
            comments[column] = comment.strip()
    return comments


class SQLiteBackend:
    def __init__(self, path: str | Path):
        path = Path(path)
        if not path.is_file():
            raise FileNotFoundError(f'No SQLite database at {path}')
        self.path = path
        self.con = sqlite3.connect(f'file:{quote(str(path.resolve()))}?mode=ro', uri=True)
        try:  # sqlite3 opens any file; it is only checked on the first query
            self.con.execute('SELECT COUNT(*) FROM sqlite_master').fetchone()
        except sqlite3.DatabaseError:
            self.con.close()
            raise

    def close(self) -> None:
        self.con.close()

    # ── Catalogue ────────────────────────────────────────────────────────────

    def relations(self) -> dict[str, tuple[str, str | None]]:
        """Addressable tables and views: name -> (type, CREATE statement)."""
        rows = self.con.execute(
            "SELECT name, type, sql FROM sqlite_master "
            "WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%' ORDER BY name")
        return {name: (kind, sql) for name, kind, sql in rows
                if IDENTIFIER.match(name) and name.lower() not in RESERVED}

    def list_handles(self) -> list[str]:
        handles = []
        for name in self.relations():
            handles += [name] + [f'{name}:{aspect}' for aspect in ASPECTS]
        return handles

    def suggest(self, payload: str) -> list[str]:
        candidates = {h.lower(): h for h in self.list_handles()}
        matches = difflib.get_close_matches(payload.lower(), list(candidates), n=3, cutoff=0.6)
        return [candidates[m] for m in matches]

    # ── Expanding ────────────────────────────────────────────────────────────

    def expand(self, payload: str) -> str:
        parts = payload.split(':')
        counted = len(parts) == 3 and parts[1].lower() == FIRST and parts[2].isdigit()
        if len(parts) > 2 and not counted:
            raise NotFound(f"Unknown handle '{payload}': a handle is {{table}}, {{table}}:schema, "
                           f"{{table}}:first or {{table}}:first:{{n}}.", self.suggest(':'.join(parts[:2])))

        relations = self.relations()
        by_lower = {name.lower(): name for name in relations}
        name = by_lower.get(parts[0].lower())
        if name is None:
            raise NotFound(f"Unknown table '{parts[0]}' in the dataset.", self.suggest(payload))
        kind, sql = relations[name]

        if len(parts) == 1:
            return self.describe(name, kind)
        aspect = parts[1].lower()
        if aspect == 'schema':
            return self.schema(name, kind, sql)
        if aspect == FIRST:
            n = int(parts[2]) if counted else FIRST_ROWS
            if not 1 <= n <= MAX_FIRST_ROWS:
                raise NotFound(f"The count in '{payload}' must be from 1 to {MAX_FIRST_ROWS}.",
                               [f'{name}:{FIRST}:{MAX_FIRST_ROWS}'])
            return self.first(name, kind, n)
        raise NotFound(f"Unknown handle '{payload}': after a table name, use schema, first or first:{{n}}.",
                       self.suggest(payload))

    def count(self, name: str) -> int:
        return self.con.execute(f'SELECT COUNT(*) FROM {quote_identifier(name)}').fetchone()[0]

    def columns(self, name: str) -> list[tuple]:
        """PRAGMA table_info rows: (cid, name, type, notnull, default, pk)."""
        return self.con.execute(f'PRAGMA table_info({quote_identifier(name)})').fetchall()

    def foreign_keys(self, name: str) -> list[tuple[list[str], str, list[str]]]:
        """(from columns, referenced table, referenced columns), one per foreign key."""
        grouped: dict[int, tuple[list[str], str, list[str]]] = {}
        for fk_id, _seq, table, src, dst, *_ in self.con.execute(
                f'PRAGMA foreign_key_list({quote_identifier(name)})'):
            entry = grouped.setdefault(fk_id, ([], table, []))
            entry[0].append(src)
            entry[2].append(dst or '')
        return [grouped[k] for k in sorted(grouped)]

    def describe(self, name: str, kind: str) -> str:
        lines = [f'{kind.capitalize()} {name}: {self.count(name)} rows.',
                 'Columns: ' + ', '.join(c[1] for c in self.columns(name)) + '.']
        fks = self.foreign_keys(name)
        if fks:
            lines.append('Foreign keys: ' + '; '.join(
                f"{', '.join(src)} references {table}({', '.join(dst)})" for src, table, dst in fks) + '.')
        return '\n'.join(lines)

    def schema(self, name: str, kind: str, sql: str | None) -> str:
        columns = self.columns(name)
        comments = column_comments(sql, [c[1] for c in columns])
        references = {src[0]: f'{table}({dst[0]})'
                      for src, table, dst in self.foreign_keys(name) if len(src) == 1}
        lines = [f'Schema of {kind} {name}:']
        for _cid, column, ctype, notnull, _default, _pk in columns:
            line = f"- {column} {ctype or 'untyped'}, {'NOT NULL' if notnull else 'nullable'}"
            if column in references:
                line += f', references {references[column]}'
            if column in comments:
                line += f': {comments[column]}'
            lines.append(line)
        key = [c[1] for c in sorted(columns, key=lambda c: c[5]) if c[5]]
        if key:
            lines.append('Primary key: ' + ', '.join(key) + '.')
        return '\n'.join(lines)

    def first(self, name: str, kind: str, n: int = FIRST_ROWS) -> str:
        table = quote_identifier(name)
        try:
            cursor = self.con.execute(f'SELECT * FROM {table} ORDER BY rowid LIMIT {int(n)}')
        except sqlite3.OperationalError:   # a view, or a WITHOUT ROWID table
            cursor = self.con.execute(f'SELECT * FROM {table} LIMIT {int(n)}')
        header = [d[0] for d in cursor.description]
        rows = cursor.fetchall()
        lines = [f'First {len(rows)} rows of {kind} {name} (of {self.count(name)}):',
                 ' | '.join(header)]
        lines += [' | '.join(format_value(v) for v in row) for row in rows]
        return '\n'.join(lines)

    # ── Queries (ds:sql) ─────────────────────────────────────────────────────

    def query(self, sql: str) -> str:
        statement = sql.strip().rstrip(';').strip()
        if not statement:
            raise NotFound('ds:sql has an empty query: put a SELECT between the backticks.')
        if not SELECT.match(statement):
            raise NotFound('ds:sql runs a single SELECT (or WITH ... SELECT) only; nothing else is run.')
        deadline = time.monotonic() + QUERY_SECONDS
        self.con.set_authorizer(lambda action, *_: sqlite3.SQLITE_OK if action in ALLOWED else sqlite3.SQLITE_DENY)
        self.con.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        try:
            cursor = self.con.execute(statement)
            if cursor.description is None:
                raise NotFound('ds:sql runs a single SELECT (or WITH ... SELECT) only; nothing else is run.')
            header = [d[0] for d in cursor.description]
            rows = cursor.fetchmany(QUERY_ROWS + 1)
        except sqlite3.OperationalError as e:
            if time.monotonic() > deadline:
                raise NotFound(f'The query took longer than {QUERY_SECONDS:g} seconds and was stopped.') from e
            raise NotFound(f"The query could not be run: {str(e).rstrip('.')}.") from e
        except (sqlite3.DatabaseError, sqlite3.ProgrammingError, sqlite3.Warning) as e:
            raise NotFound(f"The query could not be run: {str(e).rstrip('.')}.") from e
        finally:
            self.con.set_progress_handler(None, 0)
            self.con.set_authorizer(None)
        cut = len(rows) > QUERY_ROWS
        rows = rows[:QUERY_ROWS]
        if cut:
            summary = f'The first {QUERY_ROWS} rows (the query returns more; narrow it or add LIMIT to see others):'
        else:
            summary = f"{len(rows)} row{'' if len(rows) == 1 else 's'}:"
        lines = [f'Query: {statement}', summary, ' | '.join(header)]
        lines += [' | '.join(format_value(v) for v in row) for row in rows]
        return '\n'.join(lines)
