"""Hooks that agent harnesses run so ds notations are expanded without the model asking.

    python -m dataset_skill hook session-start [--format text|claude|hermes]
    python -m dataset_skill hook prompt        [--format text|claude|hermes]   (prompt on stdin)

session-start prints the one-line notation hint, once per session. prompt reads the user's
prompt and prints the expanded forms of any ds notations in it, or nothing.

--format claude reads Claude Code's hook JSON on stdin and writes
{"hookSpecificOutput": {...additionalContext}}; --format text reads and writes plain text
(the pi extension, manual testing). --format hermes reads the JSON a Hermes Agent shell hook gets
on pre_llm_call (the prompt in extra.user_message) and writes {"context": ...}; Hermes has no
session-start event that can add context, so session-start runs on pre_llm_call as well and
prints only when extra.is_first_turn is true.

Configuration, from the environment:

    DATASET_SKILL_DB           the SQLite database to describe (required for expansions)
    DATASET_SKILL_HINT         1 (default) or 0: whether session-start prints the hint
    DATASET_SKILL_INSTRUCTION  0 (default) or 1: whether each expanded form has <instruction>

The two switches are eval variants. A hook runs on every prompt, so it never fails loudly: an
unusable database becomes an <error> block for each notation, and any other failure is reported
on stderr with exit status 0 and no output, leaving the prompt untouched.
"""

from __future__ import annotations

import json
import os
import sys

from .backend import Backend, NotFound
from .notation import expand_prompt, read_notation_key
from .sqlite_backend import SQLiteBackend

CLAUDE_EVENT_NAMES = {'session-start': 'SessionStart', 'prompt': 'UserPromptSubmit'}
FORMATS = ('text', 'claude', 'hermes')
USAGE = 'usage: python -m dataset_skill hook session-start|prompt [--format text|claude|hermes]'


class UnavailableBackend:
    """Stands in when the database cannot be opened, so each notation says why."""

    def __init__(self, reason: str):
        self.reason = reason

    def list_handles(self) -> list[str]:
        return []

    def expand(self, payload: str) -> str:
        raise NotFound(self.reason)

    def suggest(self, payload: str) -> list[str]:
        return []

    def query(self, sql: str) -> str:
        raise NotFound(self.reason)


def switch(name: str, default: bool) -> bool:
    value = os.environ.get(name, '').strip().lower()
    if value in ('1', 'true', 'yes', 'on'):
        return True
    if value in ('0', 'false', 'no', 'off'):
        return False
    return default


def load_backend() -> Backend:
    path = os.environ.get('DATASET_SKILL_DB', '').strip()
    if not path:
        return UnavailableBackend('No dataset is configured; set DATASET_SKILL_DB to a SQLite file.')
    try:
        return SQLiteBackend(path)
    except Exception as e:  # noqa: BLE001 - any failure to open is reported the same way
        return UnavailableBackend(f'The dataset could not be opened: {e}')


def session_hint() -> str:
    key = read_notation_key()
    return (f"[dataset] {key}:{{table}}, {key}:{{table}}:schema, {key}:{{table}}:sample or "
            f"{key}:sql`{{select}}` in the user's message is followed by <skill-notation> blocks, "
            'each pairing the notation with its expanded form.')


# ── Entry point ──────────────────────────────────────────────────────────────

def read_prompt(stdin_text: str, fmt: str) -> str:
    if fmt == 'claude':
        return json.loads(stdin_text or '{}').get('prompt', '')
    if fmt == 'hermes':
        return hermes_extra(stdin_text).get('user_message') or ''
    return stdin_text


def hermes_extra(stdin_text: str) -> dict:
    return json.loads(stdin_text or '{}').get('extra') or {}


def format_output(text: str, event: str, fmt: str) -> str:
    if not text:
        return ''
    if fmt == 'claude':
        return json.dumps({'hookSpecificOutput': {'hookEventName': CLAUDE_EVENT_NAMES[event],
                                                  'additionalContext': text}})
    if fmt == 'hermes':
        return json.dumps({'context': text})
    return text


def parse_argv(argv: list[str]) -> tuple[str, str]:
    if not argv or argv[0] not in CLAUDE_EVENT_NAMES:
        raise ValueError(USAGE)
    event, rest = argv[0], argv[1:]
    if not rest:
        return event, 'text'
    if rest[0] == '--format' and len(rest) == 2 and rest[1] in FORMATS:
        return event, rest[1]
    raise ValueError(f'unexpected arguments: {" ".join(rest)}\n{USAGE}')


def run(event: str, fmt: str, stdin_text: str) -> str:
    if event == 'session-start':
        if fmt == 'hermes' and not hermes_extra(stdin_text).get('is_first_turn'):
            return ''
        return format_output(session_hint() if switch('DATASET_SKILL_HINT', True) else '', event, fmt)

    prompt = read_prompt(stdin_text, fmt)
    backend = load_backend()
    try:
        text = expand_prompt(prompt, backend, instruction=switch('DATASET_SKILL_INSTRUCTION', False))
    finally:
        close = getattr(backend, 'close', None)
        if close:
            close()
    return format_output(text, event, fmt)


def main(argv: list[str]) -> int:
    try:
        event, fmt = parse_argv(argv)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    try:
        stdin_text = sys.stdin.read() if event == 'prompt' or fmt == 'hermes' else ''
        output = run(event, fmt, stdin_text)
    except Exception as e:  # noqa: BLE001 - a hook must never block the user's prompt
        print(f'dataset hook {event}: {e}', file=sys.stderr)
        return 0
    if output:
        print(output)
    return 0
