"""What a call to the tool returns.

    resolve(notation, database, instruction='off') -> Result(ok, text)

`text` is the expanded form when `ok`, and otherwise why the notation could not be resolved,
with suggestions, written as notations the model can pass back, where there are any. Every
failure is a result, never an exception, so the harness always has something to hand back to
the model.

With instruction 'role' (SQLITE_TOOL_INSTRUCTION=role), the text starts with an instruction line saying how the
result relates to the notation: the same wording as the skill's <instruction> line, so the
patterns can be compared with it and without it. The default, 'off', adds nothing.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import NamedTuple

from .definition import KEY
from .notation import payload as read_payload
from .sqlite_backend import NotFound, SQLiteBackend

INSTRUCTION_VARIABLE = 'SQLITE_TOOL_INSTRUCTION'
INSTRUCTIONS = ('off', 'role')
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


def instruction_line(notation: str, ok: bool) -> str:
    """The instruction line for a result, in the skill's 'role' wording."""
    notation = notation.strip()
    if ok:
        return (f"This is the data {notation} in the user's message refers to, already looked up. "
                'Your role is to evaluate it: answer from it. There is nothing more to fetch.')
    return (f"{notation} in the user's message was looked up and could not be resolved. Your role is to "
            'evaluate this: say so, and do not guess what it refers to. There is nothing more to fetch.')


def resolve(notation: str, database: str | Path | None, instruction: str = 'off') -> Result:
    """What the tool returns for the notation; with instruction 'role', after an instruction line."""
    if instruction not in INSTRUCTIONS:
        raise ValueError(f'instruction must be one of {", ".join(INSTRUCTIONS)}, not {instruction!r}')
    result = resolve_only(notation, database)
    if instruction == 'off':
        return result
    return Result(result.ok, f'{instruction_line(notation, result.ok)}\n\n{result.text}')


def resolve_only(notation: str, database: str | Path | None) -> Result:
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
