#!/usr/bin/env python3
"""
rescore.py — re-score stored answers against the current checks in cases.toml.

    python3 eval/rescore.py --dataset us|au           rewrite `passed` and `failed_checks` in results/{id}/
    python3 eval/rescore.py --dataset us|au --check   exit 1 if any stored score differs from the current checks (CI)

Every sample keeps the model's full answer, so a corrected check is applied to past results
without calling a model again. Only `attempted_tool_call`, `passed` and `failed_checks` change; a
tool-call attempt always fails. Samples that ended in an error have no answer and are left as
they are. Line order is kept.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

EVAL = Path(__file__).resolve().parent
REPO = EVAL.parent
sys.path.insert(0, str(EVAL))

import casebook  # noqa: E402
import datasets  # noqa: E402
from score import score  # noqa: E402
import toolcalls  # noqa: E402


def rescore_line(line: dict, cases: dict) -> dict:
    if line.get('error') or line['case'] not in cases:
        return line
    calls = line.get('tool_calls') or []
    resolver = (line.get('resolver') or {}).get('tool')
    others = [c for c in calls if ((c.get('function') or {}).get('name') or c.get('name')) != resolver]
    tool_call = toolcalls.attempted(line['answer'], others)   # a call to the pattern's own tool is not one
    unanswered = tool_call or len(others) < len(calls)       # still calling its tool: no answer
    result = score(cases[line['case']], line['answer'], unanswered)
    return {**line, 'attempted_tool_call': tool_call, 'passed': result.passed, 'failed_checks': list(result.failed)}


def rescore_file(path: Path, cases: dict) -> tuple[str, int]:
    """(new text, number of samples whose score changed)"""
    out, changed = [], 0
    for raw in path.read_text().splitlines():
        if not raw.strip():
            continue
        line = json.loads(raw)
        new = rescore_line(line, cases)
        fields = ('attempted_tool_call', 'passed', 'failed_checks')
        if tuple(new.get(f) for f in fields) != tuple(line.get(f) for f in fields):
            changed += 1
        out.append(json.dumps(new, ensure_ascii=False))
    return '\n'.join(out) + '\n' if out else '', changed


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--check', action='store_true', help='exit 1 if any stored score differs (CI)')
    datasets.add_argument(parser)
    args = parser.parse_args(argv)
    ds = datasets.select(args.dataset)
    cases = {c.id: c for c in casebook.load().cases}
    total = 0
    for path in sorted(ds.results.glob('*/*.jsonl')):
        text, changed = rescore_file(path, cases)
        total += changed
        if changed:
            print(f'{path.relative_to(REPO)}: {changed} sample(s) scored differently')
            if not args.check:
                path.write_text(text)
    if args.check and total:
        print(f'stored scores do not match {ds.rel(ds.cases)}: run python3 eval/rescore.py --dataset {ds.id}')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
