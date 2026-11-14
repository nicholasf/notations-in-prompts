#!/usr/bin/env python3
"""
bare.py — generate the `bare` contexts: a minimal system prompt plus the expanded forms.

    python3 eval/bare.py            write eval/contexts/bare/<case>--<variant>.json for every cell
    python3 eval/bare.py --check    exit 1 if any committed bare context is missing or out of date

The bare context is the model's baseline: no harness, just the prompt and what dataset-skill's
hooks would add. The hint (when the variant has it) goes in the system prompt, as session-start
context; the expanded forms follow the prompt in the user's message, as both harnesses deliver
them after the prompt. Both are produced by dataset-skill itself, not copied, so they match the
hooks exactly.

The body is in a neutral format, {"system": str, "messages": [{"role", "content": str}]}, that
run.py converts for each provider.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

EVAL = Path(__file__).resolve().parent
sys.path.insert(0, str(EVAL))
sys.path.insert(0, str(EVAL.parent / 'dataset-skill' / 'src'))

import casebook  # noqa: E402
from dataset_skill.hooks import session_hint  # noqa: E402
from dataset_skill.notation import expand_prompt  # noqa: E402
from dataset_skill.sqlite_backend import SQLiteBackend  # noqa: E402
from provenance import body_sha256, database_sha256  # noqa: E402

CONTEXTS = EVAL / 'contexts' / 'bare'
SYSTEM_PROMPT = 'You are a helpful assistant.'


def context_path(case: casebook.Case, variant: casebook.Variant, root: Path = CONTEXTS) -> Path:
    return root / f'{case.id}--{variant.id}.json'


def build(case: casebook.Case, variant: casebook.Variant) -> dict:
    backend = SQLiteBackend(case.database_path)
    try:
        blocks = expand_prompt(case.prompt, backend, instruction=variant.instruction)
    finally:
        backend.close()
    system = SYSTEM_PROMPT + ('\n\n' + session_hint() if variant.hint else '')
    user = case.prompt + ('\n\n' + blocks if blocks else '')
    body = {'system': system, 'messages': [{'role': 'user', 'content': user}]}
    return {
        'provenance': {
            'context': 'bare',
            'case': case.id,
            'variant': variant.id,
            'prompt': case.prompt,
            'hint': variant.hint,
            'instruction': variant.instruction,
            'database': case.database,
            'database_content_sha256': database_sha256(case.database_path),
            'body_sha256': body_sha256(body),
        },
        'request': {'format': 'neutral', 'body': body},
    }


def render(context: dict) -> str:
    return json.dumps(context, indent=2, ensure_ascii=False) + '\n'


def main(argv: list[str]) -> int:
    check = '--check' in argv
    book = casebook.load()
    stale = []
    for case, variant in book.cells():
        path = context_path(case, variant)
        text = render(build(case, variant))
        if check:
            if not path.is_file() or path.read_text() != text:
                stale.append(str(path.relative_to(EVAL.parent)))
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
    if check:
        expected = {context_path(c, v).name for c, v in book.cells()}
        stale += [str(p.relative_to(EVAL.parent)) + ' (no such cell)'
                  for p in sorted(CONTEXTS.glob('*.json')) if p.name not in expected]
        for s in stale:
            print(f'out of date: {s}')
        return 1 if stale else 0
    print(f'wrote {len(list(book.cells()))} bare contexts to {CONTEXTS.relative_to(EVAL.parent)}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
