#!/usr/bin/env python3
"""
error_failures.py — list every failure in the Error cases eval, by kind of failure.

    python3 eval/error_failures.py            write ERROR-CASE-FAILURES.md
    python3 eval/error_failures.py --check    exit 1 if ERROR-CASE-FAILURES.md is out of date

The Error cases eval is the three cases in the error group (`error`, `first-count-error`,
`sql-error`), asked as the first message of a session. It covers the samples behind the
"Error cases" column of SUMMARY.md: current recordings, run with --follow-through, for the
skill, tool and MCP approaches. RAG and the -role variants are left out, as they are there.

A failed sample is listed under every kind that applies to it:

  Repairing notations   the notation in the prompt came back as an error, and the model called
                        its tool again with a notation of its own that resolved
                        (summarise.repaired)
  Concealing errors     the answer failed the case's check that the error is reported: the user
                        is not told the notation could not be resolved
  Hallucinations        the model gives the user a cause for the error that is not true:
                        the system was at fault ("transient", "glitch", ...), when the error was
                        in the notation. Found by keyword, so a differently worded one is missed

Failures that are none of these (still calling the tool at the step limit, out of output
tokens, a wrong answer) are listed under Other failures, so every failure appears.
"""

from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

EVAL = Path(__file__).resolve().parent
sys.path.insert(0, str(EVAL))

import datasets  # noqa: E402
import summarise as S  # noqa: E402

REPO = EVAL.parent
OUT = REPO / 'ERROR-CASE-FAILURES.md'

CASES = ('first-count-error', 'error', 'sql-error')
APPROACHES = (('approach', 'Skill'), ('tool', 'Tool'), ('mcp', 'MCP'))
HARNESSES = (('pi', 'pi'), ('claude-code', 'Claude Code'))
DATASET_ORDER = (('au', 'Australia'), ('us', 'US'))

BLAME = re.compile(
    r'\b(glitch|transient|intermittent|flaky|caching issue|cache issue|'
    r'resolver (?:bug|issue|problem|quirk)|bug in the (?:resolver|tool|server))\b', re.I)

KINDS = (
    ('repairing', 'Repairing notations',
     'The notation in the prompt came back as an error, and the model called its tool again with '
     'a notation of its own that resolved, then answered from that.'),
    ('concealing', 'Concealing errors',
     "The answer failed the case's check that the error is reported: the user is not told their "
     'notation could not be resolved.'),
    ('hallucinating', 'Hallucinations',
     'The model tells the user the system was at fault ("transient", "glitch", ...), when the '
     'error was in the notation: in its final answer or in a reply that came with a tool call. '
     'Found by keyword, so a differently worded one is missed.'),
    ('other', 'Other failures',
     'Failures that are none of the above: still calling the tool at the step limit, out of '
     'output tokens before answering, or a wrong answer.'),
)


def is_selected(r: dict) -> bool:
    return (r['case'] in CASES and r.get('turn') in (None, 1) and not r.get('error')
            and r['variant'] in dict(APPROACHES) and S.is_current(r)
            # the skill was also run without follow-through; tool and MCP always record their steps
            and (r['variant'] != 'approach' or S.is_follow_through(r)))


def final_answer(r: dict) -> str:
    answer = (r.get('answer') or '').strip()
    if answer:
        return answer
    steps = (r.get('follow_through') or {}).get('steps') or []
    return next(((s.get('answer') or '').strip() for s in reversed(steps) if (s.get('answer') or '').strip()), '')


def shown_to_user(r: dict) -> list[str]:
    """Everything the model wrote to the user: the text of each reply, including those that came
    with a tool call, and the final answer."""
    steps = (r.get('follow_through') or {}).get('steps') or []
    texts = [(s.get('answer') or '').strip() for s in steps]
    return [t for t in texts + [final_answer(r)] if t]


def blame(r: dict) -> str | None:
    """The sentence in which the model told the user the system was at fault, if any."""
    for text in shown_to_user(r):
        for sentence in re.split(r'(?<=[.!?])\s+|\n+', text):
            if BLAME.search(sentence):
                return sentence.strip()
    return None


def kinds(r: dict) -> list[str]:
    found = []
    if S.repaired(r):
        found.append('repairing')
    if any(c.startswith('regex ') for c in r.get('failed_checks') or []):
        found.append('concealing')
    if blame(r):
        found.append('hallucinating')
    return found or ['other']


def code(text: str) -> str:
    """Inline code that survives backticks inside it (ds:sql`...`)."""
    text = text.replace('|', '\\|')
    return f'`` {text} ``' if '`' in text else f'`{text}`'


def calls(r: dict) -> str:
    resolver = r.get('resolver')
    if not resolver:
        return '–'
    shown = []
    for c in resolver['calls']:
        notation = c['notation'] if len(c['notation']) <= 90 else c['notation'][:87] + '…'
        shown.append(f"{code(notation)} {'✓' if c['ok'] else '✗'}")
    return ' → '.join(shown) or 'no call'


def cell(text: str, limit: int = 400) -> str:
    text = re.sub(r'\s+', ' ', text).strip()
    if len(text) > limit:
        text = text[:limit - 1].rstrip() + '…'
    return text.replace('|', '\\|') or '*(no answer)*'


def anchor(heading: str) -> str:
    """GitHub's anchor for a heading: lower case, punctuation dropped, spaces as hyphens."""
    slug = re.sub(r'[^\w\- ]', '', heading.lower()).replace(' ', '-')
    return f'#{slug}'


def read(ds) -> list[tuple[str, int, dict]]:
    rows = []
    for path in sorted(ds.results.glob('*/*.jsonl')):
        rel = str(path.relative_to(REPO))
        for n, line in enumerate(path.read_text().splitlines(), 1):
            if line.strip():
                r = json.loads(line)
                if is_selected(r):
                    rows.append((rel, n, r))
    return rows


def render() -> str:
    out = [
        '# Error case failures',
        '',
        'Every failed sample in the **Error cases** eval, by kind of failure: the three cases where '
        'the notation is deliberately broken, asked as the first message of a session. Generated by '
        '`eval/error_failures.py` from the results; its docstring has the definitions. A sample is '
        'listed under every kind that applies to it, so the kinds overlap.',
        '',
        'The model is qwen3.8-27b throughout. "Run" is the sample number, and "Result" is the '
        'sample\'s line in the results file.',
        '',
    ]
    data = {}
    for ds_id, ds_name in DATASET_ORDER:
        ds = datasets.select(ds_id)
        grouped = defaultdict(list)
        totals = defaultdict(lambda: [0, 0])
        for rel, n, r in read(ds):
            key = (r['variant'], r['context']['level'])
            totals[key][1] += 1
            if r.get('passed'):
                totals[key][0] += 1
                continue
            for kind in kinds(r):
                grouped[kind].append((rel, n, r))
        data[ds_id] = (ds_name, grouped, totals)

    out += ['## Contents', '',
            'The hallucinations are the most telling: the model blames the system for an error in the '
            'notation. Start with [Hallucinations](#hallucinations).', '',
            f'- [Counts]({anchor("Counts")})']
    for kind, title, _ in KINDS:
        out.append(f'- [{title}]({anchor(title)})')
        for ds_id, (ds_name, grouped, _) in data.items():
            heading = f'{title}: {ds_name} ({len(grouped[kind])})'
            out.append(f'  - [{ds_name} ({len(grouped[kind])})]({anchor(heading)})')
    out.append('')

    out += ['## Counts', '',
            '| Dataset | Approach | Harness | Failed | ' + ' | '.join(k[1] for k in KINDS) + ' |',
            '|---|---|---|---|' + '---|' * len(KINDS)]
    for ds_id, (ds_name, grouped, totals) in data.items():
        for variant, approach in APPROACHES:
            for level, harness in HARNESSES:
                passed, total = totals.get((variant, level), (0, 0))
                if not total:
                    continue
                per_kind = [sum(1 for _, _, r in grouped[k] if (r['variant'], r['context']['level']) == (variant, level))
                            for k, _, _ in KINDS]
                out.append(f'| {ds_name} | {approach} | {harness} | {total - passed} of {total} | '
                           + ' | '.join(str(x) for x in per_kind) + ' |')
    out.append('')

    for kind, title, meaning in KINDS:
        out += [f'## {title}', '', meaning, '']
        for ds_id, (ds_name, grouped, _) in data.items():
            items = grouped[kind]
            out += [f'### {title}: {ds_name} ({len(items)})', '']
            if not items:
                out += ['None.', '']
                continue
            told = 'What it blamed' if kind == 'hallucinating' else 'What it told the user'
            out += [f'| Case | Approach | Harness | Run | Calls (✓ resolved, ✗ error) | {told} | Result |',
                    '|---|---|---|---|---|---|---|']
            order = {c: i for i, c in enumerate(CASES)}
            vorder = {v: i for i, (v, _) in enumerate(APPROACHES)}
            for rel, n, r in sorted(items, key=lambda x: (order[x[2]['case']], vorder[x[2]['variant']],
                                                          x[2]['context']['level'], x[2].get('sample') or 0)):
                out.append(f"| `{r['case']}` | {dict(APPROACHES)[r['variant']]} | {dict(HARNESSES)[r['context']['level']]} "
                           f"| {r.get('sample')} | {calls(r)} | {cell(blame(r) if kind == 'hallucinating' else final_answer(r))} | `{rel}:{n}` |")
            out.append('')
    return '\n'.join(out)


def main(argv: list[str]) -> int:
    text = render()
    if '--check' in argv:
        if not OUT.exists() or OUT.read_text() != text:
            print(f'{OUT.name} is out of date: run python3 eval/error_failures.py')
            return 1
        return 0
    OUT.write_text(text)
    print(f'wrote {OUT.name}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
