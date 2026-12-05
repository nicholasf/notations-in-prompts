"""Contexts for the tests, built from the casebook by dataset-skill itself, so no test depends on
a recording: a minimal system prompt, then the user's prompt with what the hooks would add (the
declaration, when the variant has it, then the blocks), in run.py's neutral format.

The tool and MCP patterns add nothing to the prompt: their context is the prompt alone, with the
pattern's tool declared (and one harness tool beside it, which the replay must drop)."""

from __future__ import annotations

import json
from pathlib import Path

import casebook
from dataset_skill.notation import declaration, expand_prompt
from dataset_skill.sqlite_backend import SQLiteBackend
from provenance import body_sha256

SYSTEM_PROMPT = 'You are a helpful assistant.'


RESOLVER_TOOLS = {'tool': 'sqlite_resolve', 'mcp': 'mcp__sqlite__sqlite_resolve'}


def tool(name: str) -> dict:
    return {'type': 'function', 'function': {'name': name, 'description': name,
                                             'parameters': {'type': 'object', 'properties': {}}}}


def build(case: casebook.Case, variant: casebook.Variant, level: str = 'pi') -> dict:
    if variant.pattern == 'rag':   # a stand-in for retrieval: no embedding model in the tests
        retrieved = '<retrieved-context>\n[1] (similarity 0.700)\nTable observations (112 rows).\n</retrieved-context>'
        body = {'system': SYSTEM_PROMPT, 'messages': [{'role': 'user', 'content': f'{case.prompt}\n\n{retrieved}'}]}
        return {'provenance': {'context': level, 'case': case.id, 'variant': variant.id, 'prompt': case.prompt,
                               'pattern': 'rag', 'body_sha256': body_sha256(body)},
                'request': {'format': 'neutral', 'body': body}}
    if variant.pattern != 'skill':
        name = RESOLVER_TOOLS[variant.pattern]
        body = {'system': SYSTEM_PROMPT, 'messages': [{'role': 'user', 'content': case.prompt}],
                'tools': [tool('bash'), tool(name)]}
        return {'provenance': {'context': level, 'case': case.id, 'variant': variant.id, 'prompt': case.prompt,
                               'pattern': variant.pattern, 'resolver_tool': name, 'body_sha256': body_sha256(body)},
                'request': {'format': 'neutral', 'body': body}}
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


def session(case: casebook.Case, variant: casebook.Variant, position: int, level: str = 'pi',
            kind: str = 'typical') -> dict:
    """A session context: the earlier turns of one script of the dataset's sessions.toml, then the case's prompt
    at `position`."""
    book = casebook.load()
    sessions = casebook.load_sessions(book)
    turns, earlier_db = sessions.earlier(case, position, kind)
    messages = []
    for i, (prompt, reply, db) in enumerate([(t.prompt, t.reply, book.database(earlier_db)) for t in turns]
                                            + [(case.prompt, None, case.database_path)]):
        added = [declaration(variant.declaration == 'described')] if i == 0 and variant.declaration != 'off' else []
        blocks = blocks_for(prompt, db, variant.instruction)
        messages.append({'role': 'user', 'content': '\n\n'.join([prompt, *added, *([blocks] if blocks else [])])})
        if reply is not None:
            messages.append({'role': 'assistant', 'content': reply})
    body = {'system': SYSTEM_PROMPT, 'messages': messages}
    return {'provenance': {'context': level, 'case': case.id, 'variant': variant.id, 'session': kind,
                           'turn': position, 'body_sha256': body_sha256(body)},
            'request': {'format': 'neutral', 'body': body}}


def write_all(root: Path, level: str = 'pi', book: casebook.Casebook | None = None) -> Path:
    """Write a context for every cell under root/level/; return root."""
    book = book or casebook.load()
    (root / level).mkdir(parents=True, exist_ok=True)
    for case, variant in book.cells():
        if not variant.in_context(level):
            continue
        (root / level / f'{case.id}--{variant.id}.json').write_text(json.dumps(build(case, variant, level)))
    return root
