"""A SQLite database as chunks of text: one per table, one per row.

A table chunk gives the table's name, row count, columns (type, NOT NULL, primary key, and the
comment from the CREATE TABLE) and foreign keys. A row chunk names each column with its value,
and the row's position in table order. Views are left out: they hold no rows of their own.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

COMMENT = re.compile(r'^\s*"?([A-Za-z_][\w]*)"?\s+[^-]*--\s*(.+?)\s*$')


@dataclass(frozen=True)
class Chunk:
    id: str      # table:{table} or row:{table}:{n}
    kind: str    # table | row
    table: str
    text: str


def connect(db: Path) -> sqlite3.Connection:
    return sqlite3.connect(f'file:{Path(db)}?mode=ro', uri=True)


def quoted(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def tables(con: sqlite3.Connection) -> list[tuple[str, str]]:
    """(name, CREATE TABLE text) for every table, internal ones left out."""
    return con.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table' "
                       "AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()


def comments(create_sql: str) -> dict[str, str]:
    """The `-- comment` on each column's line of a CREATE TABLE."""
    found = {}
    for line in (create_sql or '').splitlines():
        m = COMMENT.match(line)
        if m:
            found[m.group(1)] = m.group(2)
    return found


def table_chunk(con: sqlite3.Connection, name: str, create_sql: str) -> Chunk:
    count = con.execute(f'SELECT COUNT(*) FROM {quoted(name)}').fetchone()[0]
    notes = comments(create_sql)
    columns = []
    for _, column, kind, notnull, _, pk in con.execute(f'PRAGMA table_info({quoted(name)})'):
        flags = [kind or 'untyped'] + (['NOT NULL'] if notnull else []) + (['primary key'] if pk else [])
        columns.append(f"{column} ({', '.join(flags)})" + (f': {notes[column]}' if column in notes else ''))
    keys = [f'{row[3]} references {row[2]}({row[4]})'
            for row in con.execute(f'PRAGMA foreign_key_list({quoted(name)})')]
    text = (f'Table {name} ({count} rows). Columns: ' + '; '.join(columns) + '.'
            + (f" Foreign keys: {'; '.join(keys)}." if keys else ''))
    return Chunk(f'table:{name}', 'table', name, text)


def value(v) -> str:
    return 'null' if v is None else str(v)


def row_chunks(con: sqlite3.Connection, name: str) -> list[Chunk]:
    try:
        cursor = con.execute(f'SELECT * FROM {quoted(name)} ORDER BY rowid')
    except sqlite3.OperationalError:   # a WITHOUT ROWID table: its stored order
        cursor = con.execute(f'SELECT * FROM {quoted(name)}')
    columns = [d[0] for d in cursor.description]
    return [Chunk(f'row:{name}:{n}', 'row', name,
                  f'{name} row {n}: ' + ', '.join(f'{c} {value(v)}' for c, v in zip(columns, row)))
            for n, row in enumerate(cursor, 1)]


def chunk_database(db: Path) -> list[Chunk]:
    con = connect(db)
    try:
        out = []
        for name, create_sql in tables(con):
            out.append(table_chunk(con, name, create_sql))
            out += row_chunks(con, name)
        return out
    finally:
        con.close()
