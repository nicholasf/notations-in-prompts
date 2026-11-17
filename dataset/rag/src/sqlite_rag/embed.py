"""Embeddings from Ollama's /api/embed, with the task prefixes nomic-embed-text expects.

nomic-embed-text is trained with a prefix naming the task: `search_document: ` before a text to
be found, `search_query: ` before the text searching for it. Without them retrieval quietly gets
worse, so every call goes through here.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request

PREFIXES = {'document': 'search_document: ', 'query': 'search_query: '}
BATCH = 32
TIMEOUT = 60


class EmbedError(Exception):
    pass


def post(url: str, path: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(url.rstrip('/') + path, data=data,
                                     headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return json.loads(response.read())
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise EmbedError(f'the embedding server did not answer {path}: {e}') from e


def embed(texts: list[str], task: str, url: str, model: str) -> list[list[float]]:
    """One vector per text, in order. `task` is 'document' or 'query'."""
    prefix = PREFIXES[task]
    vectors = []
    for start in range(0, len(texts), BATCH):
        batch = [prefix + t for t in texts[start:start + BATCH]]
        got = post(url, '/api/embed', {'model': model, 'input': batch}).get('embeddings')
        if not isinstance(got, list) or len(got) != len(batch):
            raise EmbedError(f'expected {len(batch)} embeddings from {model}, got {len(got or [])}')
        vectors += got
    return vectors


def digest(url: str, model: str) -> str:
    """The model's digest on the server, so an index and its queries can be held to one model."""
    wanted = model if ':' in model else f'{model}:latest'
    for m in post(url, '/api/tags').get('models', []):
        if m.get('name') == wanted or m.get('model') == wanted:
            return m.get('digest', '')
    raise EmbedError(f'{model} is not on the embedding server (ollama pull {model})')
