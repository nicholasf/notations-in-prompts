"""Hooks that agent harnesses run so ds notations are expanded without the model asking.

    python -m dataset_skill hook session-start [--format text|claude|hermes]
    python -m dataset_skill hook prompt        [--format text|claude|hermes]   (prompt on stdin)

session-start prints the <skill-notation-key> declaration of the notation key and its forms,
once per session. prompt reads the user's prompt and prints a <skill-notation> block for each ds
notation in it, or nothing.

--format claude reads Claude Code's hook JSON on stdin and writes
{"hookSpecificOutput": {...additionalContext}}; --format text reads and writes plain text
(the pi extension, manual testing). --format hermes reads the JSON a Hermes Agent shell hook gets
on pre_llm_call (the prompt in extra.user_message) and writes {"context": ...}; Hermes has no
session-start event that can add context, so session-start runs on pre_llm_call as well and
prints only when extra.is_first_turn is true.

Configuration, from the environment:

    DATASET_SKILL_DB           the SQLite database to describe (required for expansions)
    DATASET_SKILL_DECLARATION  described (default), patterns or off: what session-start prints
                               (the declaration with each form's description, without, or nothing)
    DATASET_SKILL_INSTRUCTION  off (default), link or role: the <instruction> line in each block

The two switches are eval variants; an unknown value is reported on stderr and the default used. A hook runs on every prompt, so it never fails loudly: an
unusable database becomes an <error> block for each notation, and any other failure is reported
on stderr with exit status 0 and no output, leaving the prompt untouched.
"""

from __future__ import annotations

import json
import os
import sys

from .backend import Backend, NotFound
from .notation import INSTRUCTIONS, declaration, expand_prompt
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


DECLARATIONS = ('described', 'patterns', 'off')


def choice(name: str, choices: tuple[str, ...], default: str) -> str:
    value = os.environ.get(name, '').strip().lower()
    if not value:
        return default
    if value not in choices:
        print(f'dataset hook: {name}={value!r} is not one of {", ".join(choices)}; using {default}',
              file=sys.stderr)
        return default
    return value


def load_backend() -> Backend:
    path = os.environ.get('DATASET_SKILL_DB', '').strip()
    if not path:
        return UnavailableBackend('No dataset is configured; set DATASET_SKILL_DB to a SQLite file.')
    try:
        return SQLiteBackend(path)
    except Exception as e:  # noqa: BLE001 - any failure to open is reported the same way
        return UnavailableBackend(f'The dataset could not be opened: {e}')


def session_start_text() -> str:
    setting = choice('DATASET_SKILL_DECLARATION', DECLARATIONS, 'described')
    return '' if setting == 'off' else declaration(descriptions=setting == 'described')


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
        return format_output(session_start_text(), event, fmt)

    prompt = read_prompt(stdin_text, fmt)
    backend = load_backend()
    try:
        text = expand_prompt(prompt, backend, instruction=choice('DATASET_SKILL_INSTRUCTION', INSTRUCTIONS, 'off'))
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
