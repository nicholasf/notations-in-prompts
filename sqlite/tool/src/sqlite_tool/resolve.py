"""What a call to the tool returns.

    resolve(notation, database) -> Result(ok, text)

`text` is the expanded form when `ok`, and otherwise why the notation could not be resolved,
with suggestions, written as notations the model can pass back, where there are any. Every
failure is a result, never an exception, so the harness always has something to hand back to
the model.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import NamedTuple

from .definition import KEY
from .notation import payload as read_payload
from .sqlite_backend import NotFound, SQLiteBackend

DB_VARIABLE = 'SQLITE_TOOL_DB'


class Result(NamedTuple):
    ok: bool
    text: str


def failure(notation: str, reason: str) -> Result:
    return Result(False, f'{notation.strip()} could not be resolved. {reason}')


def reason(e: NotFound) -> str:
    """The error's message, with its suggestions written as notations the model can pass back."""
    if not e.suggestions:
        return e.message
    return f"{e.message} Did you mean: {', '.join(KEY + ':' + s for s in e.suggestions)}?"


def resolve(notation: str, database: str | Path | None) -> Result:
    try:
        payload = read_payload(notation)
    except NotFound as e:
        return failure(notation, reason(e))
    if not database:
        return failure(notation, f'No database is configured; set {DB_VARIABLE} to a SQLite file.')
    try:
        backend = SQLiteBackend(database)
    except (OSError, sqlite3.DatabaseError) as e:
        return failure(notation, f'The database could not be opened: {e}.')
    try:
        if payload[:4].lower() == 'sql`':
            return Result(True, backend.query(payload[4:-1]))
        return Result(True, backend.expand(payload))
    except NotFound as e:
        return failure(notation, reason(e))
    finally:
        backend.close()
