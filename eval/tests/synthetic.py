"""Contexts for the tests, built from the casebook by dataset-skill itself, so no test depends on
a recording: a minimal system prompt, then the user's prompt with what the hooks would add (the
declaration, when the variant has it, then the blocks), in run.py's neutral format."""

from __future__ import annotations

import json
from pathlib import Path

import casebook
from dataset_skill.notation import declaration, expand_prompt
from dataset_skill.sqlite_backend import SQLiteBackend
from provenance import body_sha256

SYSTEM_PROMPT = 'You are a helpful assistant.'


def build(case: casebook.Case, variant: casebook.Variant, level: str = 'pi') -> dict:
    backend = SQLiteBackend(case.database_path)
    try:
        blocks = expand_prompt(case.prompt, backend, instruction=variant.instruction)
    finally:
        backend.close()
    added = [declaration(variant.declaration == 'described')] if variant.declaration != 'off' else []
    added += [blocks] if blocks else []
    body = {'system': SYSTEM_PROMPT,
            'messages': [{'role': 'user', 'content': '\n\n'.join([case.prompt, *added])}]}
    return {'provenance': {'context': level, 'case': case.id, 'variant': variant.id,
                           'body_sha256': body_sha256(body)},
            'request': {'format': 'neutral', 'body': body}}


def blocks_for(prompt: str, database: Path, instruction: str) -> str:
    backend = SQLiteBackend(database)
    try:
        return expand_prompt(prompt, backend, instruction=instruction)
    finally:
        backend.close()


def session(case: casebook.Case, variant: casebook.Variant, position: int, level: str = 'pi') -> dict:
    """A session context: the earlier turns of eval/sessions.toml, then the case's prompt at `position`."""
    sessions = casebook.load_sessions(casebook.load())
    turns, earlier_db = sessions.earlier(case, position)
    messages = []
    for i, (prompt, reply, db) in enumerate([(t.prompt, t.reply, casebook.DATA / earlier_db) for t in turns]
                                            + [(case.prompt, None, case.database_path)]):
        added = [declaration(variant.declaration == 'described')] if i == 0 and variant.declaration != 'off' else []
        blocks = blocks_for(prompt, db, variant.instruction)
        messages.append({'role': 'user', 'content': '\n\n'.join([prompt, *added, *([blocks] if blocks else [])])})
        if reply is not None:
            messages.append({'role': 'assistant', 'content': reply})
    body = {'system': SYSTEM_PROMPT, 'messages': messages}
    return {'provenance': {'context': level, 'case': case.id, 'variant': variant.id, 'turn': position,
                           'body_sha256': body_sha256(body)},
            'request': {'format': 'neutral', 'body': body}}


def write_all(root: Path, level: str = 'pi', book: casebook.Casebook | None = None) -> Path:
    """Write a context for every cell under root/level/; return root."""
    book = book or casebook.load()
    (root / level).mkdir(parents=True, exist_ok=True)
    for case, variant in book.cells():
        (root / level / f'{case.id}--{variant.id}.json').write_text(json.dumps(build(case, variant, level)))
    return root
