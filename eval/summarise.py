#!/usr/bin/env python3
"""
summarise.py — regenerate SUMMARY.md from results/.

    python3 eval/summarise.py           write SUMMARY.md
    python3 eval/summarise.py --check   exit 1 if SUMMARY.md is not what the results give (CI)

Pass rates are counted over samples that got an answer; samples that ended in an error (endpoint
down, context too long) are counted separately and never as failures. A model is identified by
its name and digest, so a model update shows up as a separate row rather than being averaged in.
The side run (with tools) is reported apart from the main run.

Failures are split by kind: a tool-call attempt after an expanded form (the model had the answer
and went looking instead), a tool-call attempt after an error block, and an answer with no tool
call that failed its checks. A context file's block kind is read from the file itself.

Tool-call attempts always fail, and get their own section: their rate, their motive (read from
the reasoning by keyword rules in toolcalls.py, so approximate), whether the reasoning already
held the answer, the tools named, and one short example of each motive.

A sample whose context hash is not the committed context's current hash was run against an
earlier version of that context (the hint's wording changed, say). Those samples are reported
in their own section, never averaged in with current ones.
"""

from __future__ import annotations

import json
import statistics
import sys
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

EVAL = Path(__file__).resolve().parent
REPO = EVAL.parent
sys.path.insert(0, str(EVAL))

import casebook  # noqa: E402
import toolcalls  # noqa: E402

RESULTS = REPO / 'results'
SUMMARY = REPO / 'SUMMARY.md'
LEVELS = ('bare', 'pi', 'claude-code')
LABELS = {'bare': 'bare', 'pi': 'pi (recorded context)', 'claude-code': 'claude-code (recorded context)'}

READING = '''## How to read this

- **Context** (rows): what surrounds the prompt. `bare` is a minimal system prompt. `pi` and
  `claude-code` are real requests recorded once through each harness (against a local stub
  model) and replayed here to the model under test, one turn, with tool definitions removed. No
  harness runs during the eval.
- **Variant** (columns): how the `<skill-notation>` blocks are introduced; see the table below.
- **Case**: one prompt and its checks, in `eval/cases.toml`. The "by case" tables break each
  context down by case.
- **Cell**: one context × case × variant. **Sample**: one call to the model, scored pass or fail.
- **Pass rate**: passed samples over samples that got an answer; errors (endpoint down, context
  too long) are counted apart.
- **Tool-call attempt**: an answer that tried to call a tool instead of answering (a real call,
  one written out as text, or the model writing its own `<skill-notation>` block). Tools are
  removed from the request, so the call never runs: a tool-call attempt always fails, whatever
  else its text contains. Lowering their rate is a goal in itself, so they are reported apart.
- **Motive** of an attempt, read from its reasoning and the call by keyword rules in
  `eval/toolcalls.py` (approximate): *imitated the hook* (wrote its own `<skill-notation>`
  block), *calling the notation as a tool* (a Skill or ToolSearch call, or running `ds:…` as a
  command), *looking for the data itself* (more than the block gave: the whole table, a file, the
  right table after an error block), *verifying the expanded form* (had the answer, checked it
  anyway), or *other*. Attempts are also split by situation: after an expanded form or after an
  error block. **Answer already in its reasoning**: the case's
  positive checks pass on the reasoning, so the model had worked out the answer before the call.
- **Expanded form**: what a notation resolves to. **Error block**: a block for a notation that
  could not be resolved (the `error` case).
'''


def read_results(root: Path = RESULTS) -> list[dict]:
    lines = []
    for path in sorted(root.glob('*/*.jsonl')):
        for line in path.read_text().splitlines():
            if line.strip():
                lines.append(json.loads(line))
    return lines


def rate(passed: int, total: int) -> str:
    return f'{round(100 * passed / total)}% ({passed}/{total})' if total else '–'


@lru_cache(maxsize=None)
def block_is_error(context_file: str) -> bool:
    """Whether the recorded context's <skill-notation> block is an error block."""
    try:
        return '<error>' in (REPO / context_file).read_text()
    except OSError:
        return False


@lru_cache(maxsize=None)
def current_hash(context_file: str) -> str:
    try:
        return json.loads((REPO / context_file).read_text())['provenance']['body_sha256']
    except (OSError, KeyError, ValueError):
        return ''


def is_current(r: dict) -> bool:
    return r['context'].get('body_sha256') == current_hash(r['context']['file'])


def failure_kind(r: dict) -> str | None:
    if r.get('error') or r.get('passed'):
        return None
    if r.get('attempted_tool_call'):
        return 'tool-error' if block_is_error(r['context']['file']) else 'tool-expanded'
    return 'wrong'


def model_label(r: dict) -> str:
    return f"{r['runner']} / {r['model']['name']} `{r['model']['digest'][:12]}`"


def group(results: list[dict]) -> dict:
    """{(model label, tools, earlier contexts): [result, ...]}"""
    groups: dict = defaultdict(list)
    for r in results:
        groups[(model_label(r), r['tools'], not is_current(r))].append(r)
    return groups


def pass_table(rs: list[dict], variants: list[str], levels: list[str]) -> list[str]:
    out = ['Pass rate: context ↓, variant →', '',
           '| context | ' + ' | '.join(f'`{v}`' for v in variants) + ' | errors |',
           '|---|' + '---|' * (len(variants) + 1)]
    for lvl in levels:
        row = []
        for v in variants:
            answered = [r for r in rs if r['context']['level'] == lvl and r['variant'] == v and not r.get('error')]
            row.append(rate(sum(bool(r['passed']) for r in answered), len(answered)))
        errors = sum(1 for r in rs if r['context']['level'] == lvl and r.get('error'))
        out.append(f'| {LABELS.get(lvl, lvl)} | ' + ' | '.join(row) + f' | {errors} |')
    return out + ['']


def failure_table(rs: list[dict], levels: list[str]) -> list[str]:
    out = ['Failures by kind, all variants:', '',
           '| context | answered | failed | tool-call attempt after an expanded form '
           '| tool-call attempt after an error block | answered without a tool call |',
           '|---|---|---|---|---|---|']
    for lvl in levels:
        answered = [r for r in rs if r['context']['level'] == lvl and not r.get('error')]
        kinds = [failure_kind(r) for r in answered]
        out.append(f'| {LABELS.get(lvl, lvl)} | {len(answered)} | {sum(k is not None for k in kinds)} | '
                   f"{kinds.count('tool-expanded')} | {kinds.count('tool-error')} | {kinds.count('wrong')} |")
    return out + ['']


def timing_table(rs: list[dict], levels: list[str]) -> list[str]:
    out = ['Time per sample (model and hardware together; machines differ between models):', '',
           '| context | samples | median | 90th percentile | mean output tokens | total |',
           '|---|---|---|---|---|---|']
    for lvl in levels:
        timed = [r for r in rs if r['context']['level'] == lvl and not r.get('error') and r.get('duration_s')]
        if not timed:
            continue
        durations = sorted(r['duration_s'] for r in timed)
        p90 = durations[min(len(durations) - 1, int(0.9 * len(durations)))]
        tokens = round(statistics.mean(r.get('output_tokens') or 0 for r in timed))
        total = sum(durations)
        out.append(f'| {LABELS.get(lvl, lvl)} | {len(timed)} | {statistics.median(durations):.1f} s | '
                   f'{p90:.1f} s | {tokens} | {total / 3600:.1f} h |')
    return out + ['']


def one_line(text: str, limit: int) -> str:
    text = ' '.join(text.split()).replace('|', '\\|')
    return text if len(text) <= limit else '…' + text[-limit:]


def tool_call_section(rs: list[dict], cases: dict, variants: list[str], levels: list[str]) -> list[str]:
    answered = [r for r in rs if not r.get('error')]
    attempts = [r for r in answered if r.get('attempted_tool_call')]
    out = ['### Tool-call attempts', '',
           'Share of answered samples that were a tool-call attempt: context ↓, variant →', '',
           '| context | ' + ' | '.join(f'`{v}`' for v in variants) + ' |',
           '|---|' + '---|' * len(variants)]
    for lvl in levels:
        row = []
        for v in variants:
            cell = [r for r in answered if r['context']['level'] == lvl and r['variant'] == v]
            row.append(rate(sum(bool(r.get('attempted_tool_call')) for r in cell), len(cell)))
        out.append(f'| {LABELS.get(lvl, lvl)} | ' + ' | '.join(row) + ' |')
    if not attempts:
        return out + ['', 'No tool-call attempts.', '']

    motives = {id(r): toolcalls.motive(r['answer'], r.get('thinking') or '', r.get('tool_calls')) for r in attempts}
    columns = [(lvl, err) for lvl in levels for err in (False, True)]
    groups = {c: [r for r in attempts if r['context']['level'] == c[0]
                  and block_is_error(r['context']['file']) == c[1]] for c in columns}
    out += ['', 'Attempts by motive and situation (all variants): context, then after an expanded form / '
            'after an error block', '',
            '| motive | ' + ' | '.join(f'{lvl}: after {"error block" if err else "expanded form"}'
                                       for lvl, err in columns) + ' |',
            '|---|' + '---|' * len(columns)]
    for m in toolcalls.MOTIVES:
        out.append(f'| {m} | ' + ' | '.join(str(sum(motives[id(r)] == m for r in groups[c])) for c in columns) + ' |')
    out.append('| **all attempts** | ' + ' | '.join(str(len(groups[c])) for c in columns) + ' |')
    out.append('| of which the answer was already in its reasoning | ' + ' | '.join(
        str(sum(toolcalls.answer_in_reasoning(cases[r['case']], r.get('thinking') or '')
                for r in groups[c] if r['case'] in cases)) for c in columns) + ' |')
    by_level = {lvl: [r for r in attempts if r['context']['level'] == lvl] for lvl in levels}
    out += ['', 'Tools named in attempts (an attempt can name several; "none" is a call with no readable name):', '',
            '| context | tools |', '|---|---|']
    for lvl in levels:
        counts: dict = defaultdict(int)
        for r in by_level[lvl]:
            for name in toolcalls.tools_named(r['answer'], r.get('tool_calls')) or ['none']:
                counts[name] += 1
        out.append(f'| {LABELS.get(lvl, lvl)} | ' + ', '.join(
            f'`{n}` {c}' for n, c in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))) + ' |')

    cells: dict = defaultdict(lambda: [0, 0])
    for r in answered:
        cell = cells[(r['case'], r['variant'], r['context']['level'])]
        cell[0] += bool(r.get('attempted_tool_call'))
        cell[1] += 1
    out += ['', '<details><summary>Tool-call attempts by case (' + ' / '.join(levels) + ')</summary>', '',
            '| case | ' + ' | '.join(f'`{v}`' for v in variants) + ' |', '|---|' + '---|' * len(variants)]
    for case in cases:
        row = [' / '.join(str(cells[(case, v, lvl)][0]) if (case, v, lvl) in cells else '–' for lvl in levels)
               for v in variants]
        if any(c != ' / '.join(['–'] * len(levels)) for c in row):
            out.append(f'| {case} | ' + ' | '.join(row) + ' |')
    out += ['', '</details>', '', '<details><summary>One example of each motive</summary>', '']
    for m in toolcalls.MOTIVES:
        example = next((r for r in sorted(attempts, key=lambda r: (r['context']['file'], r['sample']))
                        if motives[id(r)] == m), None)
        if example:
            out += [f"**{m}** ({example['context']['level']}, `{example['case']}`, `{example['variant']}`)", '',
                    f"> reasoning: {one_line(example.get('thinking') or '(none)', 300)}", '>',
                    f"> answer: {one_line(example['answer'], 300)}", '']
    return out + ['</details>', '']


def case_tables(rs: list[dict], cases: list[str], variants: list[str], levels: list[str]) -> list[str]:
    cells: dict = defaultdict(lambda: [0, 0])
    for r in rs:
        if not r.get('error'):
            cell = cells[(r['context']['level'], r['case'], r['variant'])]
            cell[0] += bool(r['passed'])
            cell[1] += 1
    out = []
    for lvl in levels:
        out += [f'<details><summary>{LABELS.get(lvl, lvl)}: by case</summary>', '',
                '| case | ' + ' | '.join(f'`{v}`' for v in variants) + ' |',
                '|---|' + '---|' * len(variants)]
        for case in cases:
            row = [rate(*cells[(lvl, case, v)]) if (lvl, case, v) in cells else '–' for v in variants]
            out.append(f'| {case} | ' + ' | '.join(row) + ' |')
        out += ['', '</details>', '']
    return out


def render(results: list[dict], book: casebook.Casebook) -> str:
    cases = [c.id for c in book.cases]
    variants = [v.id for v in book.variants]
    out = ['# Summary', '',
           'Generated by `python3 eval/summarise.py` from `results/`. Do not edit by hand.', '',
           READING,
           '| variant | session hint | instruction line | description |', '|---|---|---|---|']
    out += [f"| `{v.id}` | {'yes' if v.hint else 'no'} | {'yes' if v.instruction else 'no'} | {v.description} |"
            for v in book.variants]
    out.append('')
    if not results:
        return '\n'.join(out + ['No results yet.', ''])

    for (label, tools, earlier), rs in sorted(group(results).items()):
        levels = [lvl for lvl in LEVELS if any(r['context']['level'] == lvl for r in rs)]
        heading = f"## {label}{' — side run, tools kept' if tools else ''}"
        if earlier:
            heading += ' — earlier versions of the contexts'
        out += [heading, '']
        if earlier:
            out += ['These samples were run against contexts that have since changed (their hash no longer '
                    'matches the committed context), so they are kept apart from current results.', '']
        out += pass_table(rs, variants, levels)
        out += failure_table(rs, levels)
        out += tool_call_section(rs, {c.id: c for c in book.cases}, variants, levels)
        out += timing_table(rs, levels)
        out += case_tables(rs, cases, variants, levels)
    return '\n'.join(out)


def main(argv: list[str]) -> int:
    text = render(read_results(), casebook.load())
    if '--check' in argv:
        if not SUMMARY.is_file() or SUMMARY.read_text() != text:
            print('SUMMARY.md is out of date: run python3 eval/summarise.py')
            return 1
        return 0
    SUMMARY.write_text(text)
    print(f'wrote {SUMMARY.relative_to(REPO)}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
