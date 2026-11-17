"""The index: every chunk's text and vector, in one JSON file.

JSON, so it can be read, diffed and visualised. At a few hundred chunks it costs nothing to load
or scan (README.md, "Is JSON slower?"). Vectors are rounded to DECIMALS places, which roughly
halves the file and does not change which chunks come out on top.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from .chunks import chunk_database
from .embed import digest, embed

DECIMALS = 6
DEFAULT_MODEL = 'nomic-embed-text'


class IndexFileError(Exception):
    pass


def build(db: Path, url: str, model: str = DEFAULT_MODEL) -> dict:
    chunks = chunk_database(db)
    if not chunks:
        raise IndexFileError(f'{db} has no tables to index')
    model_digest = digest(url, model)
    vectors = embed([c.text for c in chunks], 'document', url, model)
    return {
        'model': model,
        'digest': model_digest,
        'dimensions': len(vectors[0]),
        'database': Path(db).name,
        'chunks': [{**asdict(c), 'vector': [round(x, DECIMALS) for x in v]} for c, v in zip(chunks, vectors)],
    }


def write(index: dict, path: Path) -> None:
    """One chunk per line, so a diff shows which chunks changed."""
    head = {k: v for k, v in index.items() if k != 'chunks'}
    lines = [json.dumps(c, separators=(',', ':')) for c in index['chunks']]
    text = json.dumps(head, indent=2)[:-2] + ',\n  "chunks": [\n    ' + ',\n    '.join(lines) + '\n  ]\n}\n'
    Path(path).write_text(text)


def read(path: Path) -> dict:
    try:
        index = json.loads(Path(path).read_text())
    except (OSError, ValueError) as e:
        raise IndexFileError(f'cannot read the index {path}: {e}') from e
    if not index.get('chunks') or not index.get('model'):
        raise IndexFileError(f'{path} is not an index: no chunks or no model')
    return index
