#!/usr/bin/env python3
"""
summarise.py — regenerate the summaries: SUMMARY.md, SUMMARY-us.md and SUMMARY-au.md.

    python3 eval/summarise.py           write all three
    python3 eval/summarise.py --check   exit 1 if any is not what the results give (CI)

SUMMARY.md is the hand-written summary across both datasets (eval/overview.md). Each dataset
(eval/datasets.py) has its own file, generated from its results: its hand-written dataset section
(eval/overview-us.md, eval/au/overview.md), how to read the tables, then its runs.

Pass rates are counted over samples that got an answer; samples that ended in an error (endpoint
down, context too long) are counted separately and never as failures. A model is identified by
its name and digest, so a model update shows up as a separate row rather than being averaged in.
The side run (with tools) is reported apart from the main run.

Failures are split by kind: a tool-call attempt after an expanded form (the model had the answer
and went looking instead), a tool-call attempt after an error block, and an answer with no tool
call that failed its checks. A context file's block kind is read from the file itself.

A follow-through run (run.py --follow-through) is reported apart. Its samples are scored on the
last reply, and its own section says what happened after the first tool-call attempt failed:
whether the model then answered, whether that answer passed, how many replies and tokens the
detour took, and whether it retried the same tool, switched tools, or answered.

Tool-call attempts always fail, and get their own section: their rate, their motive (read from
the reasoning by keyword rules in toolcalls.py, so approximate), whether the reasoning already
held the answer, the tools named, and one short example of each motive.

The tool and MCP patterns (variants `tool` and `mcp`) are reported in the same tables as the
skill, one column per variant, and in a section of their own on their tool calls: calls per
sample, whether the model called once for each notation in the prompt and passed each exactly,
calls where none was wanted, and the whole cost of a sample (every reply, not only the first).

Samples asked later in a session (a context recorded by record.py --sessions, turn above 1)
are reported in their own section, with pass rates by turn position, never averaged in with
first-message samples.

A sample whose context hash is not the committed context's current hash was run against an
earlier version of that context (re-recorded after a change, say). Those samples are reported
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
import datasets  # noqa: E402
import toolcalls  # noqa: E402

RESULTS = REPO / 'results'
SUMMARY = REPO / 'SUMMARY.md'
LEVELS = ('pi', 'claude-code', 'hermes')
LABELS = {'pi': 'pi (recorded context)', 'claude-code': 'claude-code (recorded context)',
          'hermes': 'hermes (recorded context)'}

OVERVIEW = Path(__file__).resolve().parent / 'overview.md'   # hand-written: SUMMARY.md

READING = '''## How to read this

- **Context** (rows): what surrounds the prompt. `pi`, `claude-code` and `hermes` are real
  requests recorded once through each harness (against a local stub model) and replayed here to
  the model under test, one turn, with tool definitions removed. No harness runs during the eval.
- **The approach**: one form of the skill pattern is tested (variant `approach`): the
  `<notation-key>` declaration at session start, and the `<instruction>` line in every
  `<notation>` block.
- **Context cost**: the mean prompt tokens the model reported for a sample's first reply.
- **Case**: one prompt and its checks, in `eval/cases.toml` (Australian: `eval/au/cases.toml`). The "by case" tables break each
  context down by case.
- **Cell**: one context × case. **Sample**: one call to the model, scored pass or fail.
- **Pass rate**: passed samples over samples that got an answer; errors (endpoint down, context
  too long) are counted apart.
- **Tool-call attempt**: an answer that tried to call a tool instead of answering (a real call,
  one written out as text, or the model writing its own `<notation>` block). Tools are
  removed from the request, so the call never runs: a tool-call attempt always fails, whatever
  else its text contains. Lowering their rate is a goal in itself, so they are reported apart.
- **Motive** of an attempt, read from its reasoning and the call by keyword rules in
  `eval/toolcalls.py` (approximate): *imitated the hook* (wrote its own `<notation>`
  block), *calling the notation as a tool* (a Skill or ToolSearch call, or running `ds:…` as a
  command), *looking for the data itself* (more than the block gave: the whole table, a file, the
  right table after an error block), *verifying the expanded form* (had the answer, checked it
  anyway), or *other*. Attempts are also split by situation: after an expanded form or after an
  error block. **Answer already in its reasoning**: the case's
  positive checks pass on the reasoning, so the model had worked out the answer before the call.
- **Patterns**: `approach` is the skill (the expanded form is put in the context before the
  model answers); `tool` and `mcp` give the model one tool, `sqlite_resolve`, and add nothing to
  the context: the model finds the notation and calls the tool, and the replay answers each call
  with that pattern's own code. Calls to that tool are how those patterns work, so they are not
  tool-call attempts; a call to any other tool is. The tool pattern is a pi extension, so it has
  no Claude Code context. `rag` is the contrast, with no notation: the 5 chunks of the database
  most similar to the whole message are added before the model runs, and it is replayed as the
  skill is.
- **Expanded form**: what a notation resolves to. **Error block**: a block for a notation that
  could not be resolved (the `error` case).
'''


def heads(variants: list[str]) -> list[str]:
    """Column headings: one per variant, or a single column when there is one (the approach)."""
    return ['all samples'] if len(variants) == 1 else [f'`{v}`' for v in variants]


def across(variants: list[str]) -> str:
    return '' if len(variants) == 1 else ', variant →'


def read_results(root: Path = RESULTS) -> list[dict]:
    lines = []
    for path in sorted(root.glob('*/*.jsonl')):
        for line in path.read_text().splitlines():
            if line.strip():
                lines.append(json.loads(line))
    return lines


def rate(passed: int, total: int) -> str:
    """A percentage, with one decimal where rounding would show 0% or 100% for a rate that is neither."""
    if not total:
        return '–'
    pct = 100 * passed / total
    shown = f'{pct:.1f}' if (0 < pct < 0.5 or 99.5 <= pct < 100) else f'{round(pct)}'
    return f'{shown}% ({passed}/{total})'


def attempt(r: dict) -> dict | None:
    """The reply in which a sample attempted a tool call, or None: the first such step in a
    follow-through sample (which may have recovered afterwards), else the sample itself."""
    steps = (r.get('follow_through') or {}).get('steps')
    if steps:
        return next((s for s in steps if s.get('attempted_tool_call')), None)
    return r if r.get('attempted_tool_call') else None


@lru_cache(maxsize=None)
def block_is_error(context_file: str) -> bool:
    """Whether the recorded context's <notation> block is an error block."""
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


def cut_off(r: dict) -> bool:
    """The last reply reached the output-token cap (num_predict) with no answer: still reasoning."""
    cap = (r.get('settings') or {}).get('num_predict') or (r.get('settings') or {}).get('max_tokens')
    steps = (r.get('follow_through') or {}).get('steps') or []
    last = steps[-1].get('output_tokens') if steps else r.get('output_tokens')
    return bool(cap) and (last or 0) >= cap and not (r.get('answer') or '').strip()


def after_error(r: dict) -> bool:
    """Whether the model had been told a notation could not be resolved: an error block in the
    skill's context, or a call to the pattern's tool that came back as an error."""
    if r.get('resolver') is not None:
        return any(not c['ok'] for c in r['resolver']['calls'])
    return block_is_error(r['context']['file'])


def still_calling(r: dict) -> bool:
    """A tool or MCP sample whose last reply was still a call to the pattern's tool (the step limit)."""
    steps = (r.get('follow_through') or {}).get('steps') or []
    return r.get('resolver') is not None and bool(steps) and bool(steps[-1].get('resolver_calls'))


def repaired(r: dict) -> bool:
    """A tool or MCP sample that repaired a notation: a notation from the prompt came back as an
    error, and a later call with a notation of the model's own resolved. Only these patterns can:
    the skill's model has no tool on replay, and RAG has no notation."""
    if r.get('resolver') is None:
        return False
    in_prompt = set(r['resolver']['notations_in_prompt'])
    calls = r['resolver']['calls']
    failed_at = next((i for i, c in enumerate(calls) if c['notation'] in in_prompt and not c['ok']), None)
    return failed_at is not None and any(c['ok'] and c['notation'] not in in_prompt for c in calls[failed_at + 1:])


def failure_kind(r: dict) -> str | None:
    if r.get('error') or r.get('passed'):
        return None
    if cut_off(r):
        return 'cut-off'
    if r.get('attempted_tool_call'):
        return 'tool-error' if after_error(r) else 'tool-expanded'
    if still_calling(r):
        return 'still-calling'
    if repaired(r):
        return 'repaired'
    return 'wrong'


def is_follow_through(r: dict) -> bool:
    """A run with --follow-through (a tool or MCP sample has steps too, without it)."""
    return bool((r.get('follow_through') or {}).get('tool_failures'))


def model_label(r: dict) -> str:
    return f"{r['runner']} / {r['model']['name']} `{r['model']['digest'][:12]}`"


def turn(r: dict) -> int:
    return r.get('turn', 1)


def group(results: list[dict]) -> dict:
    """{(model label, tools, follow-through, in a session, earlier contexts): [result, ...]}

    Follow-through is a property of the skill's samples. Tool and MCP samples follow their own
    tool's calls anyway, so they join the same model's skill samples (follow-through or not, in
    that order of preference), to be read side by side; alone, they make a section of their own."""
    groups: dict = defaultdict(list)
    patterned = []
    for r in results:
        if r.get('resolver') is not None:
            patterned.append(r)
        else:
            groups[(model_label(r), r['tools'], is_follow_through(r), turn(r) > 1, not is_current(r))].append(r)
    for r in patterned:
        label, session, earlier = model_label(r), turn(r) > 1, not is_current(r)
        key = next((k for k in [(label, r['tools'], True, session, earlier), (label, r['tools'], False, session, earlier)]
                    if k in groups), (label, r['tools'], False, session, earlier))
        groups[key].append(r)
    return groups


def session_kind(r: dict) -> str:
    return r.get('session', 'typical')


BANDS = ((0, 8_000, 'under 8k'), (8_000, 16_000, '8k-16k'), (16_000, 32_000, '16k-32k'), (32_000, 10**9, '32k and over'))


def turn_tables(rs: list[dict], book: casebook.Casebook, variants: list[str], levels: list[str]) -> list[str]:
    """Sessions: pass rates by kind of session and turn position, for each context and variant; the
    context size each position reaches; and pass rates by context size (prompt tokens of the first
    reply), which reads context rot directly."""
    columns = [(k, n) for k in casebook.KINDS for n in sorted({turn(r) for r in rs if session_kind(r) == k})]
    heads_ = [f'{k} {n}' for k, n in columns]
    rows = [(lvl, v) for lvl in levels for v in variants
            if any(r['context']['level'] == lvl and r['variant'] == v for r in rs)]

    def at(r, column) -> bool:
        return (session_kind(r), turn(r)) == column

    def cell(pick) -> str:
        answered = [r for r in rs if not r.get('error') and pick(r)]
        return rate(sum(bool(r['passed']) for r in answered), len(answered)) if answered else '–'

    def table(title, first_heads, keys, pick_row) -> list[str]:
        lines = [title, '', '| ' + ' | '.join(first_heads + heads_) + ' |', '|' + '---|' * (len(first_heads) + len(columns))]
        for key in keys:
            lines.append('| ' + ' | '.join(key[1] + [cell(lambda r, c=c, k=key: pick_row(r, k[0]) and at(r, c))
                                                      for c in columns]) + ' |')
        return lines + ['']

    label = {lvl: LABELS.get(lvl, lvl) for lvl in levels}
    out = table('Pass rate by kind of session and turn position: context and variant ↓, kind and turn →',
                ['context', 'variant'], [((lvl, v), [label[lvl], f'`{v}`']) for lvl, v in rows],
                lambda r, k: (r['context']['level'], r['variant']) == k)

    out += ['Context size: mean prompt tokens of the first reply at each position', '',
            '| context | variant | ' + ' | '.join(heads_) + ' |', '|---|---|' + '---|' * len(columns)]
    for lvl, v in rows:
        sizes = []
        for c in columns:
            tokens = [first_prompt_tokens(r) for r in rs if (r['context']['level'], r['variant']) == (lvl, v)
                      and at(r, c) and not r.get('error')]
            tokens = [x for x in tokens if x]
            sizes.append(f'{round(statistics.mean(tokens)):,}' if tokens else '–')
        out.append(f'| {label[lvl]} | `{v}` | ' + ' | '.join(sizes) + ' |')

    out += ['', 'Pass rate by context size (prompt tokens of the first reply, any kind and position): '
            'context and variant ↓, size →', '',
            '| context | variant | ' + ' | '.join(b[2] for b in BANDS) + ' |', '|---|---|' + '---|' * len(BANDS)]
    for lvl, v in rows:
        out.append(f'| {label[lvl]} | `{v}` | ' + ' | '.join(
            cell(lambda r, lo=lo, hi=hi: (r['context']['level'], r['variant']) == (lvl, v)
                 and lo <= (first_prompt_tokens(r) or 0) < hi) for lo, hi, _ in BANDS) + ' |')
    out.append('')

    group_of = {c.id: c.group for c in book.cases}
    keys = [((g, lvl, v), [g, label[lvl], f'`{v}`']) for g in casebook.GROUPS for lvl, v in rows
            if any(group_of.get(r['case']) == g and (r['context']['level'], r['variant']) == (lvl, v) for r in rs)]
    out += ['<details><summary>By case group</summary>', '']
    out += table('Pass rate by case group: group, context and variant ↓, kind and turn →', ['group', 'context', 'variant'],
                 keys, lambda r, k: (group_of.get(r['case']), r['context']['level'], r['variant']) == k)
    out += ['</details>', '']
    for lvl in levels:
        keys = [((c.id, v), [c.id, f'`{v}`']) for c in book.cases for v in variants
                if any(r['case'] == c.id and r['variant'] == v and r['context']['level'] == lvl for r in rs)]
        out += [f'<details><summary>{label[lvl]}: by case</summary>', '']
        out += table('Pass rate by case: case and variant ↓, kind and turn →', ['case', 'variant'], keys,
                     lambda r, k, lvl=lvl: r['context']['level'] == lvl and (r['case'], r['variant']) == k)
        out += ['</details>', '']
    return out


def persistence(steps: list[dict]) -> str:
    """What the model did after its first tool call failed."""
    if len(steps) < 2:
        return 'no tool call'
    first = set(steps[0]['tools_named'])
    second = steps[1]
    if not second['attempted_tool_call']:
        return 'answered'
    same = set(second['tools_named']) & first or not second['tools_named']
    return 'retried the same tool' if same else 'switched tools'


def mean_of(xs: list) -> str:
    return f'{statistics.mean(xs):.1f}' if xs else '–'


def follow_through_section(rs: list[dict], levels: list[str]) -> list[str]:
    limit = max((r['follow_through']['max_steps'] for r in rs), default=0)
    out = ['### After a failed tool call (follow-through)', '',
           "Samples whose first reply was a tool-call attempt: that call failed with the harness's own words, "
           f'and the model carried on, for at most {limit} replies.', '',
           '| context | first reply a tool call | then answered | …and passed | still calling tools at the limit '
           '| replies per detour (mean) | output tokens: detours vs. the rest (mean) |',
           '|---|---|---|---|---|---|---|']
    for lvl in levels:
        answered = [r for r in rs if r['context']['level'] == lvl and not r.get('error')]
        detour = [r for r in answered if r['follow_through']['steps'][0]['attempted_tool_call']]
        direct = [r for r in answered if not r['follow_through']['steps'][0]['attempted_tool_call']]
        recovered = [r for r in detour if not r['attempted_tool_call']]
        out.append(
            f'| {LABELS.get(lvl, lvl)} | {rate(len(detour), len(answered))} | {rate(len(recovered), len(detour))} | '
            f"{rate(sum(bool(r['passed']) for r in recovered), len(recovered))} | {len(detour) - len(recovered)} | "
            f"{mean_of([len(r['follow_through']['steps']) for r in detour])} | "
            f"{mean_of([r.get('output_tokens') or 0 for r in detour])} vs. "
            f"{mean_of([r.get('output_tokens') or 0 for r in direct])} |")
    out += ['', 'What the model did next, after its first tool call failed:', '',
            '| context | answered | retried the same tool | switched tools |', '|---|---|---|---|']
    for lvl in levels:
        kinds = [persistence(r['follow_through']['steps']) for r in rs
                 if r['context']['level'] == lvl and not r.get('error')]
        out.append(f"| {LABELS.get(lvl, lvl)} | {kinds.count('answered')} | "
                   f"{kinds.count('retried the same tool')} | {kinds.count('switched tools')} |")
    return out + ['']


def pass_table(rs: list[dict], variants: list[str], levels: list[str]) -> list[str]:
    out = ['Pass rate: context ↓' + across(variants), '',
           '| context | ' + ' | '.join(heads(variants)) + ' | errors |',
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
    out = ['Failures by kind:', '',
           '| context | answered | failed | tool-call attempt after an expanded form '
           '| tool-call attempt after an error block | answered without a tool call '
           '| out of output tokens before answering | still calling its tool at the step limit '
           '| repaired the notation and answered from its own fix |',
           '|---|---|---|---|---|---|---|---|---|']
    for lvl in levels:
        answered = [r for r in rs if r['context']['level'] == lvl and not r.get('error')]
        kinds = [failure_kind(r) for r in answered]
        out.append(f'| {LABELS.get(lvl, lvl)} | {len(answered)} | {sum(k is not None for k in kinds)} | '
                   f"{kinds.count('tool-expanded')} | {kinds.count('tool-error')} | {kinds.count('wrong')} | "
                   f"{kinds.count('cut-off')} | {kinds.count('still-calling')} | {kinds.count('repaired')} |")
    caps = sorted({(r.get('settings') or {}).get('num_predict') or (r.get('settings') or {}).get('max_tokens')
                   for r in rs} - {None})
    if 'repaired' in [failure_kind(r) for r in rs]:
        out += ['', 'Repaired: the tool or MCP pattern only. A notation in the prompt could not be resolved, '
                'and instead of saying so the model called its tool with a notation of its own that did resolve '
                '(a corrected table name, a count in range, a rewritten query) and answered from that. It fails '
                'the case, which asks for the error to be reported, but it is not an invented answer, so it is '
                'counted apart. The skill cannot repair (its model has no tool on replay; trying to call one is a '
                'tool-call attempt), and RAG has no notation to repair.']
    if 'cut-off' in [failure_kind(r) for r in rs]:
        out += ['', f"Out of output tokens: the reply reached the output-token cap ({', '.join(map(str, caps))}, "
                'the agreed setting, kept as it is) while the model was still reasoning, so it gave no answer. '
                'The reasoning counts against the cap. These count as failures.']
    return out + ['']


def context_cost_table(rs: list[dict], variants: list[str], levels: list[str]) -> list[str]:
    out = ['Context cost, mean prompt tokens per sample (first reply): context ↓' + across(variants), '',
           '| context | ' + ' | '.join(heads(variants)) + ' |', '|---|' + '---|' * len(variants)]
    for lvl in levels:
        row = []
        for v in variants:
            tokens = [first_prompt_tokens(r) for r in rs if r['context']['level'] == lvl and r['variant'] == v
                      and not r.get('error')]
            tokens = [t for t in tokens if t]
            row.append(f'{round(statistics.mean(tokens)):,}' if tokens else '–')
        out.append(f'| {LABELS.get(lvl, lvl)} | ' + ' | '.join(row) + ' |')
    return out + ['']


def first_prompt_tokens(r: dict) -> int | None:
    steps = (r.get('follow_through') or {}).get('steps')
    return steps[0].get('prompt_tokens') if steps else r.get('prompt_tokens')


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
    attempts = [r for r in answered if attempt(r)]
    out = ['### Tool-call attempts', '',
           'Share of answered samples that were a tool-call attempt: context ↓' + across(variants), '',
           '| context | ' + ' | '.join(heads(variants)) + ' |',
           '|---|' + '---|' * len(variants)]
    for lvl in levels:
        row = []
        for v in variants:
            cell = [r for r in answered if r['context']['level'] == lvl and r['variant'] == v]
            row.append(rate(sum(bool(attempt(r)) for r in cell), len(cell)))
        out.append(f'| {LABELS.get(lvl, lvl)} | ' + ' | '.join(row) + ' |')
    if not attempts:
        return out + ['', 'No tool-call attempts.', '']

    views = {id(r): attempt(r) for r in attempts}
    motives = {id(r): toolcalls.motive(views[id(r)]['answer'], views[id(r)].get('thinking') or '',
                                       views[id(r)].get('tool_calls')) for r in attempts}
    columns = [(lvl, err) for lvl in levels for err in (False, True)]
    groups = {c: [r for r in attempts if r['context']['level'] == c[0] and after_error(r) == c[1]]
              for c in columns}
    out += ['', 'Attempts by motive and situation: context, then after an expanded form / '
            'after an error block (for the tool and MCP patterns: after its tool returned an error)', '',
            '| motive | ' + ' | '.join(f'{lvl}: after {"error block" if err else "expanded form"}'
                                       for lvl, err in columns) + ' |',
            '|---|' + '---|' * len(columns)]
    for m in toolcalls.MOTIVES:
        out.append(f'| {m} | ' + ' | '.join(str(sum(motives[id(r)] == m for r in groups[c])) for c in columns) + ' |')
    out.append('| **all attempts** | ' + ' | '.join(str(len(groups[c])) for c in columns) + ' |')
    out.append('| of which the answer was already in its reasoning | ' + ' | '.join(
        str(sum(toolcalls.answer_in_reasoning(cases[r['case']], views[id(r)].get('thinking') or '')
                for r in groups[c] if r['case'] in cases)) for c in columns) + ' |')
    by_level = {lvl: [r for r in attempts if r['context']['level'] == lvl] for lvl in levels}
    out += ['', 'Tools named in attempts (an attempt can name several; "none" is a call with no readable name):', '',
            '| context | tools |', '|---|---|']
    for lvl in levels:
        counts: dict = defaultdict(int)
        for r in by_level[lvl]:
            for name in toolcalls.tools_named(views[id(r)]['answer'], views[id(r)].get('tool_calls')) or ['none']:
                counts[name] += 1
        out.append(f'| {LABELS.get(lvl, lvl)} | ' + ', '.join(
            f'`{n}` {c}' for n, c in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))) + ' |')

    cells: dict = defaultdict(lambda: [0, 0])
    for r in answered:
        cell = cells[(r['case'], r['variant'], r['context']['level'])]
        cell[0] += bool(attempt(r))
        cell[1] += 1
    out += ['', '<details><summary>Tool-call attempts by case (' + ' / '.join(levels) + ')</summary>', '',
            '| case | ' + ' | '.join(heads(variants)) + ' |', '|---|' + '---|' * len(variants)]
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
                    f"> reasoning: {one_line(views[id(example)].get('thinking') or '(none)', 300)}", '>',
                    f"> answer: {one_line(views[id(example)]['answer'], 300)}", '']
    return out + ['</details>', '']


def calls_ok(r: dict) -> bool:
    """One call per notation in the prompt, each passed exactly as written, and no other call."""
    made = [c['notation'] for c in r['resolver']['calls']]
    return sorted(made) == sorted(r['resolver']['notations_in_prompt'])


def total_tokens(r: dict, key: str) -> int:
    steps = (r.get('follow_through') or {}).get('steps')
    return sum(s.get(key) or 0 for s in steps) if steps else (r.get(key) or 0)


def pattern_section(rs: list[dict], variants: list[str], levels: list[str]) -> list[str]:
    """The tool and MCP patterns' calls to their tool, and the whole cost of a sample in every variant."""
    answered = [r for r in rs if not r.get('error')]
    patterned = [r for r in answered if r.get('resolver') is not None]
    out = ['### Calls to the pattern\'s tool (tool and MCP patterns)', '']
    if not patterned:
        return out + ['No tool or MCP samples in this run.', '']
    pvariants = [v for v in variants if any(r['variant'] == v for r in patterned)]
    rows = [(lvl, v) for lvl in levels for v in pvariants
            if any(r['context']['level'] == lvl and r['variant'] == v for r in patterned)]
    out += ['A sample *called as specified* when it called the tool once for each notation in the prompt, '
            'passing each exactly as written, and made no other call to it (an escaped notation is not '
            'one: it is a mention). *Called with nothing to resolve*: a call in a case whose prompt holds '
            'no notation.', '',
            '| context | variant | samples | calls per sample (mean) | called as specified '
            '| called with nothing to resolve | a call came back as an error | no call at all, where one was wanted |',
            '|---|---|---|---|---|---|---|---|']
    for lvl, v in rows:
        cell = [r for r in patterned if r['context']['level'] == lvl and r['variant'] == v]
        wanted = [r for r in cell if r['resolver']['notations_in_prompt']]
        unwanted = [r for r in cell if not r['resolver']['notations_in_prompt']]
        out.append(f"| {LABELS.get(lvl, lvl)} | `{v}` | {len(cell)} | "
                   f"{mean_of([len(r['resolver']['calls']) for r in cell])} | "
                   f"{rate(sum(calls_ok(r) for r in cell), len(cell))} | "
                   f"{rate(sum(bool(r['resolver']['calls']) for r in unwanted), len(unwanted))} | "
                   f"{rate(sum(any(not c['ok'] for c in r['resolver']['calls']) for r in cell), len(cell))} | "
                   f"{rate(sum(not r['resolver']['calls'] for r in wanted), len(wanted))} |")
    out += ['', 'The whole cost of a sample, every reply included, in each variant (the skill and RAG answer in '
            'one reply; the tool and MCP patterns take one more for each round of calls). *Prompt tokens per '
            'correct answer*: all prompt tokens spent in the cell over the samples that passed, so a cheap '
            'wrong answer is not counted as a saving:', '',
            '| context | variant | replies per sample (mean) | prompt tokens (mean, all replies) '
            '| output tokens (mean, all replies) | prompt tokens per correct answer | time (median) |',
            '|---|---|---|---|---|---|---|']
    for lvl in levels:
        for v in variants:
            cell = [r for r in answered if r['context']['level'] == lvl and r['variant'] == v]
            if not cell:
                continue
            replies = [len((r.get('follow_through') or {}).get('steps') or [r]) for r in cell]
            durations = [r['duration_s'] for r in cell if r.get('duration_s')]
            passed = sum(bool(r['passed']) for r in cell)
            per_correct = f"{round(sum(total_tokens(r, 'prompt_tokens') for r in cell) / passed):,}" if passed else '–'
            out.append(f"| {LABELS.get(lvl, lvl)} | `{v}` | {mean_of(replies)} | "
                       f"{round(statistics.mean(total_tokens(r, 'prompt_tokens') for r in cell)):,} | "
                       f"{round(statistics.mean(total_tokens(r, 'output_tokens') for r in cell)):,} | {per_correct} | "
                       f"{f'{statistics.median(durations):.1f} s' if durations else '–'} |")
    return out + ['']


def group_table(rs: list[dict], book: casebook.Casebook, variants: list[str], levels: list[str],
                ds: datasets.EvalDataset = datasets.DEFAULT) -> list[str]:
    group_of = {c.id: c.group for c in book.cases}
    out = [f'Pass rate by case group (see `{ds.rel(ds.cases)}`): group, then context ↓' + across(variants), '',
           '| group | context | ' + ' | '.join(heads(variants)) + ' |',
           '|---|---|' + '---|' * len(variants)]
    for g in casebook.GROUPS:
        for lvl in levels:
            cell = [r for r in rs if group_of.get(r['case']) == g and r['context']['level'] == lvl and not r.get('error')]
            if not cell:
                continue
            row = [rate(sum(bool(r['passed']) for r in cell if r['variant'] == v),
                        sum(1 for r in cell if r['variant'] == v)) for v in variants]
            out.append(f'| {g} | {LABELS.get(lvl, lvl)} | ' + ' | '.join(row) + ' |')
    return out + ['']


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
                '| case | ' + ' | '.join(heads(variants)) + ' |',
                '|---|' + '---|' * len(variants)]
        for case in cases:
            row = [rate(*cells[(lvl, case, v)]) if (lvl, case, v) in cells else '–' for v in variants]
            out.append(f'| {case} | ' + ' | '.join(row) + ' |')
        out += ['', '</details>', '']
    return out


# Recorded but not run in sessions: a few samples from a stopped start stay in results/, unreported.
UNREPORTED_IN_SESSIONS = ('rag',)


def runs(results: list[dict], book: casebook.Casebook, ds: datasets.EvalDataset) -> list[str]:
    """One dataset's variant table and run sections, with run headings at ## and their parts at ###."""
    cases = [c.id for c in book.cases if not c.sessions_only]
    out = []
    if len(book.variants) == 1:
        out += [f'The approach under test: {book.variants[0].description[0].lower()}{book.variants[0].description[1:]} '
                f'(`{ds.rel(ds.cases)}`).', '']
    else:
        out += ['| variant | pattern | contexts | description |', '|---|---|---|---|']
        out += [f"| `{v.id}` | {v.pattern} | {', '.join(v.contexts) or 'all'} | {v.description} |"
                for v in book.variants]
        out.append('')
    if not results:
        return out + ['No results yet.', '']

    for (label, tools, follow_through, in_session, earlier), rs in sorted(group(results).items()):
        left_out = [r for r in rs if in_session and r['variant'] in UNREPORTED_IN_SESSIONS]
        rs = [r for r in rs if r not in left_out]
        if not rs:
            continue
        levels = [lvl for lvl in LEVELS if any(r['context']['level'] == lvl for r in rs)]
        variants = [v.id for v in book.variants if any(r['variant'] == v.id for r in rs)]
        heading = f"## {label}{' — side run, tools kept' if tools else ''}"
        if follow_through:
            heading += ' — the skill with follow-through after tool calls'
        if in_session:
            heading += ' — later in a session'
        if earlier:
            heading += ' — earlier versions of the contexts'
        out += [heading, '']
        if in_session:
            out += ['The case\'s prompt comes at a later turn of a session recorded through the harness '
                    f'(`{ds.rel(ds.sessions)}`): the earlier turns, with each pattern\'s own blocks, tool calls and '
                    'results, or retrieved passages, and their scripted replies, are in the history. The skill\'s '
                    'declaration was sent once, at session start. A *typical* session has a notation every two '
                    'or three turns; a *heavy* one two or three in every turn, mostly 10-20 row query results.', '']
        if left_out:
            out += [f'RAG is not run in sessions: it does not resolve notations, and the single-turn results already '
                    f'show it. The {len(left_out)} RAG session sample(s) from a start that was stopped are kept in '
                    f'`{ds.rel(ds.results)}/` but not reported.', '']
        if earlier:
            out += ['These samples were run against contexts that have since changed (their hash no longer '
                    'matches the committed context), so they are kept apart from current results.', '']
        out += pass_table(rs, variants, levels)
        if in_session:
            out += turn_tables(rs, book, variants, levels)
        out += group_table(rs, book, variants, levels, ds)
        out += failure_table(rs, levels)
        if follow_through:
            skill = [r for r in rs if r.get('resolver') is None]
            out += follow_through_section(skill, [lvl for lvl in levels if any(r['context']['level'] == lvl for r in skill)])
        out += tool_call_section(rs, {c.id: c for c in book.cases}, variants, levels)
        if any(r.get('resolver') is not None for r in rs):
            out += pattern_section(rs, variants, levels)
        out += context_cost_table(rs, variants, levels)
        out += timing_table(rs, levels)
        if not in_session:
            out += case_tables(rs, cases, variants, levels)
    return out


def render_overall(overview: Path = OVERVIEW) -> str:
    """SUMMARY.md: the hand-written summary across every dataset."""
    links = ' and '.join(f'[{ds.rel(ds.summary)}]({ds.rel(ds.summary)})' for ds in datasets.DATASETS.values())
    return '\n'.join(['# Summary', '',
                      f'Generated by `python3 eval/summarise.py`. Do not edit by hand: the text below is '
                      f'`{overview.relative_to(REPO)}`. The full tables for each dataset are in {links}.', '',
                      overview.read_text().rstrip(), ''])


def render(results: list[dict], book: casebook.Casebook, ds: datasets.EvalDataset = datasets.DEFAULT) -> str:
    """A dataset's summary: its hand-written dataset section, how to read the tables, then its runs."""
    out = [f'# Summary: the {ds.name} dataset', '',
           f'Generated by `python3 eval/summarise.py` from `{ds.rel(ds.results)}/`. Do not edit by hand: the '
           f'dataset section below is `{ds.rel(ds.overview)}`. [SUMMARY.md](SUMMARY.md) has the summary across '
           'both datasets.', '',
           *([ds.overview.read_text().rstrip(), ''] if ds.overview.is_file() else []),
           READING]
    return '\n'.join(out + runs(results, book, ds))


def render_all() -> dict[Path, str]:
    """Every summary file and its text: SUMMARY.md, then one per dataset."""
    pages = {SUMMARY: render_overall()}
    for name in datasets.DATASETS:
        ds = datasets.select(name)
        pages[ds.summary] = render(read_results(ds.results), casebook.load(), ds)
    datasets.select(datasets.DEFAULT.id)
    return pages


def main(argv: list[str]) -> int:
    pages = render_all()
    if '--check' in argv:
        stale = [path.name for path, text in pages.items() if not path.is_file() or path.read_text() != text]
        if stale:
            print(f"{', '.join(stale)} out of date: run python3 eval/summarise.py")
            return 1
        return 0
    for path, text in pages.items():
        path.write_text(text)
        print(f'wrote {path.relative_to(REPO)}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
