"""The hook a harness calls on each user message: the retrieved block, in the harness's format.

    python -m sqlite_rag hook --format text     the message on stdin; the block on stdout
    python -m sqlite_rag hook --format claude   Claude Code's UserPromptSubmit JSON on stdin;
                                                {"hookSpecificOutput": {..., "additionalContext"}}

Configuration, from the environment:
    SQLITE_RAG_INDEX    the index (JSON) built by `python -m sqlite_rag index`
    SQLITE_RAG_OLLAMA   the Ollama server that embeds the message
    SQLITE_RAG_TOP_K    how many chunks to add (default 5)

When retrieval fails, nothing is added and the reason goes to stderr: the message still reaches
the model, without retrieved context.
"""

from __future__ import annotations

import json
import os
import sys

from .embed import EmbedError
from .index import IndexFileError, read
from .retrieve import TOP_K, block, search

FORMATS = ('text', 'claude')
INDEX_VARIABLE, OLLAMA_VARIABLE, TOP_K_VARIABLE = 'SQLITE_RAG_INDEX', 'SQLITE_RAG_OLLAMA', 'SQLITE_RAG_TOP_K'


class ConfigError(Exception):
    pass


def message_from(stdin: str, fmt: str) -> str:
    if fmt == 'claude':
        try:
            return str(json.loads(stdin or '{}').get('prompt', ''))
        except ValueError:
            return ''
    return stdin


def retrieved(message: str, env: dict) -> str:
    if not message.strip():
        return ''
    for name in (INDEX_VARIABLE, OLLAMA_VARIABLE):
        if not env.get(name):
            raise ConfigError(f'{name} is not set')
    try:
        k = int(env.get(TOP_K_VARIABLE) or TOP_K)
    except ValueError as e:
        raise ConfigError(f'{TOP_K_VARIABLE} must be a whole number') from e
    return block(search(read(env[INDEX_VARIABLE]), message, env[OLLAMA_VARIABLE], k))


def output(text: str, fmt: str) -> str:
    if fmt == 'claude':
        return json.dumps({'hookSpecificOutput': {'hookEventName': 'UserPromptSubmit',
                                                  'additionalContext': text}}) if text else ''
    return text


def run(fmt: str, stdin: str, env: dict | None = None) -> tuple[str, str]:
    """(stdout, stderr) for one call."""
    try:
        return output(retrieved(message_from(stdin, fmt), dict(os.environ if env is None else env)), fmt), ''
    except (ConfigError, EmbedError, IndexFileError) as e:
        return '', f'sqlite-rag: no retrieved context: {e}'


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] != '--format' or argv[1] not in FORMATS:
        print('usage: python -m sqlite_rag hook --format text|claude', file=sys.stderr)
        return 2
    out, err = run(argv[1], sys.stdin.read())
    if out:
        print(out)
    if err:
        print(err, file=sys.stderr)
    return 0
