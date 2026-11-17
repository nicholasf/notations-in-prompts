"""python -m sqlite_rag index {database} {index.json} | retrieve {message} | hook --format text|claude

index     chunks the database, embeds every chunk and writes the index (JSON). The model is
          SQLITE_RAG_MODEL (default nomic-embed-text), on the Ollama server SQLITE_RAG_OLLAMA.
retrieve  prints the block the hook would add for the message.
hook      what a harness calls on each user message (see hook.py).
"""

import os
import sys

from . import hook
from .embed import EmbedError
from .index import DEFAULT_MODEL, IndexFileError, build, write

USAGE = 'usage: python -m sqlite_rag index {database} {index.json} | retrieve {message} | hook --format text|claude'


def main(argv: list[str]) -> int:
    if argv[:1] == ['hook']:
        return hook.main(argv[1:])
    if len(argv) == 3 and argv[0] == 'index':
        url = os.environ.get(hook.OLLAMA_VARIABLE)
        if not url:
            print(f'{hook.OLLAMA_VARIABLE} is not set', file=sys.stderr)
            return 1
        try:
            index = build(argv[1], url, os.environ.get('SQLITE_RAG_MODEL') or DEFAULT_MODEL)
        except (EmbedError, IndexFileError) as e:
            print(e, file=sys.stderr)
            return 1
        write(index, argv[2])
        print(f"{len(index['chunks'])} chunks, {index['dimensions']} dimensions, "
              f"{index['model']} {index['digest'][:12]} -> {argv[2]}")
        return 0
    if len(argv) == 2 and argv[0] == 'retrieve':
        out, err = hook.run('text', argv[1])
        print(out or err, file=sys.stdout if out else sys.stderr)
        return 0 if out else 1
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
