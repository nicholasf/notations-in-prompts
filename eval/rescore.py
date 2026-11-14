#!/usr/bin/env python3
"""
rescore.py — re-score stored answers against the current checks in cases.toml.

    python3 eval/rescore.py           rewrite `passed` and `failed_checks` in results/
    python3 eval/rescore.py --check   exit 1 if any stored score differs from the current checks (CI)

Every sample keeps the model's full answer, so a corrected check is applied to past results
without calling a model again. Only `passed` and `failed_checks` change; samples that ended in
an error have no answer and are left as they are. Line order is kept.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

EVAL = Path(__file__).resolve().parent
REPO = EVAL.parent
sys.path.insert(0, str(EVAL))

import casebook  # noqa: E402
from score import score  # noqa: E402

RESULTS = REPO / 'results'


def rescore_line(line: dict, cases: dict) -> dict:
    if line.get('error') or line['case'] not in cases:
        return line
    result = score(cases[line['case']], line['answer'])
    return {**line, 'passed': result.passed, 'failed_checks': list(result.failed)}


def rescore_file(path: Path, cases: dict) -> tuple[str, int]:
    """(new text, number of samples whose score changed)"""
    out, changed = [], 0
    for raw in path.read_text().splitlines():
        if not raw.strip():
            continue
        line = json.loads(raw)
        new = rescore_line(line, cases)
        if (new.get('passed'), new.get('failed_checks')) != (line.get('passed'), line.get('failed_checks')):
            changed += 1
        out.append(json.dumps(new, ensure_ascii=False))
    return '\n'.join(out) + '\n' if out else '', changed


def main(argv: list[str]) -> int:
    cases = {c.id: c for c in casebook.load().cases}
    total = 0
    for path in sorted(RESULTS.glob('*/*.jsonl')):
        text, changed = rescore_file(path, cases)
        total += changed
        if changed:
            print(f'{path.relative_to(REPO)}: {changed} sample(s) scored differently')
            if '--check' not in argv:
                path.write_text(text)
    if '--check' in argv and total:
        print('stored scores do not match cases.toml: run python3 eval/rescore.py')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
