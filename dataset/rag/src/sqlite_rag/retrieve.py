"""Retrieval: the chunks most similar to a message, and the block that carries them.

Similarity is cosine: the dot product of two vectors over the product of their lengths. 1 means
they point the same way, 0 that they are unrelated. Every chunk is scored; at a few hundred
chunks a plain loop takes milliseconds.
"""

from __future__ import annotations

import math

from .embed import EmbedError, digest, embed

TOP_K = 5
BLOCK = 'retrieved-context'


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norms = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norms if norms else 0.0


def top(index: dict, query: list[float], k: int = TOP_K) -> list[tuple[float, dict]]:
    """The k chunks closest to the query vector, most similar first (ties in index order)."""
    scored = [(cosine(query, c['vector']), i, c) for i, c in enumerate(index['chunks'])]
    scored.sort(key=lambda s: (-s[0], s[1]))
    return [(score, chunk) for score, _, chunk in scored[:k]]


def search(index: dict, message: str, url: str, k: int = TOP_K) -> list[tuple[float, dict]]:
    """Embed the message with the index's own model, held to the index's digest, and rank."""
    if index.get('digest') and digest(url, index['model']) != index['digest']:
        raise EmbedError(f"{index['model']} on the server is not the one the index was built with: "
                         'rebuild the index')
    (vector,) = embed([message], 'query', url, index['model'])
    return top(index, vector, k)


def block(results: list[tuple[float, dict]]) -> str:
    """The retrieved chunks as the model sees them."""
    if not results:
        return ''
    lines = [f'<{BLOCK}>',
             "Passages retrieved from the database for the user's message, most similar first:"]
    for n, (score, chunk) in enumerate(results, 1):
        lines += ['', f'[{n}] (similarity {score:.3f})', chunk['text']]
    return '\n'.join(lines + [f'</{BLOCK}>'])
