#!/usr/bin/env python3
"""
run.py — replay recorded contexts against real models, score the answers, keep every sample.

    python3 eval/run.py --dataset us|au --model <name> [--model ...] [--contexts pi,claude-code,hermes]
                        [--cases a,b] [--variants a,b] [--turns 1,10,25,50] [--sessions typical,heavy] [-n 20] [--tools]
                        [--follow-through] [--num-ctx N] [--max-requests N] [--dry-run]

Models come from models.toml (gitignored; copy models.example.toml). For each model, context
level, case and variant, run.py sends the context's request N times and appends one JSON line per
sample to results/<runner>/<model>.jsonl. It resumes: cells that already have N good samples for
the same model digest and context are skipped, so an interrupted run can simply be restarted.

What it records with every sample: the model's name, exact ID and digest, the decoding settings
(temperature, num_ctx, seed), the context's body hash and database hash, the answer, any reasoning
the model returned separately, tool calls, token counts and whether it passed. Never the endpoint,
a hostname, or anything else from the local environment.

A context's turn is where in the session the case's prompt comes: 1 for a first message, or
the position of a session recorded by record.py --sessions. Every result line carries it.
--num-ctx overrides the model's num_ctx for the run (sessions need more), and is recorded.

Tools are stripped from the request in the main run, so a model answers instead of calling one;
--tools keeps them, for the side run that logs tool calls.

--follow-through continues past a tool-call attempt instead of stopping at it: the call fails as
it would in the harness with its tools disabled (the wording recorded in eval/tool-failures/ by
record.py --tool-failures), and the model carries on, for at most MAX_STEPS replies. Every step
is kept; the sample is scored on the last reply, so it passes only if the model came back and
answered from the expanded form.

The tool and MCP patterns (variants `tool` and `mcp`) are replayed with their one tool kept,
whatever --tools says: calling it is how those patterns resolve a notation. Each call is answered
by that pattern's own code (dataset/tool, dataset/mcp) against the case's database, as the harness
would answer it, and the model carries on, for at most MAX_STEPS replies. Every call is recorded
(the notation passed, whether it resolved), with the notations the prompt holds, so summarise.py
can say whether the model called once per notation. A call to any other tool, or one written out
as text, is a tool-call attempt as in the skill pattern.

Guards: a context whose body no longer matches its recorded hash is refused; a context too long
for the model's num_ctx is refused rather than silently truncated; a reply that fills num_ctx is
recorded as an error; a paid provider (anthropic) needs an explicit --max-requests.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import time
import tomllib
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass, field
from pathlib import Path

EVAL = Path(__file__).resolve().parent
REPO = EVAL.parent
sys.path.insert(0, str(EVAL))

import casebook  # noqa: E402
import datasets  # noqa: E402
from provenance import body_sha256  # noqa: E402
for _src in ('dataset/skill/src', 'dataset/tool/src', 'dataset/mcp/src'):
    sys.path.insert(0, str(REPO / _src))
from dataset_skill.notation import find_notations  # noqa: E402
from sqlite_mcp.resolve import resolve as mcp_resolve  # noqa: E402  (the pattern's code, not its server)
from sqlite_tool.resolve import resolve as tool_resolve  # noqa: E402
from score import score  # noqa: E402
import toolcalls  # noqa: E402

CONTEXTS: Path | None = None   # main() sets both from --dataset; tests point them at their own
RESULTS: Path | None = None
MODELS = REPO / 'models.toml'
TOOL_FAILURES = EVAL / 'tool-failures'
MAX_STEPS = 5
LEVELS = ('pi', 'claude-code', 'hermes')
CHARS_PER_TOKEN_LOWER_BOUND = 3      # for refusing contexts that cannot fit; real ratios are higher
PAID_PROVIDERS = {'anthropic'}
TIMEOUT = 900


class RunError(Exception):
    pass


# ── Models ───────────────────────────────────────────────────────────────────

@dataclass
class Model:
    name: str
    provider: str
    endpoint: str
    model: str
    digest: str = ''
    num_ctx: int = 32768
    num_predict: int = 2048
    temperature: float = 0.7
    think: bool | None = None
    api_key_env: str = ''

    def settings(self, seed: int) -> dict:
        settings = {'temperature': self.temperature, 'seed': seed, 'num_predict': self.num_predict}
        if self.provider == 'ollama':
            settings['num_ctx'] = self.num_ctx
            settings['think'] = self.think
        return settings

    def identity(self) -> dict:
        """What a result line records about the model: never the endpoint."""
        return {'name': self.name, 'provider': self.provider, 'model': self.model, 'digest': self.digest}


def load_models(path: Path = MODELS) -> tuple[str, dict[str, Model]]:
    if not path.is_file():
        raise RunError(f'no {path.name}; copy models.example.toml to {path.name} and list your models')
    raw = tomllib.loads(path.read_text())
    runner = raw.get('runner', {}).get('name', '')
    if not runner or not runner.replace('-', '').replace('_', '').isalnum():
        raise RunError(f'{path.name}: set [runner] name to a short label (letters, digits, - or _)')
    known = set(Model.__dataclass_fields__)
    models = {}
    for m in raw.get('model', []):
        unknown = set(m) - known
        if unknown:
            raise RunError(f"{path.name}: model {m.get('name', '?')}: unknown keys {sorted(unknown)}")
        model = Model(**m)
        if model.provider not in PROVIDERS:
            raise RunError(f'{model.name}: provider must be one of {sorted(PROVIDERS)}')
        models[model.name] = model
    return runner, models


# ── Contexts ─────────────────────────────────────────────────────────────────

@dataclass
class Context:
    level: str
    path: Path
    case: str
    variant: str
    format: str                 # neutral | openai | anthropic
    body: dict
    provenance: dict = field(default_factory=dict)

    @property
    def pattern(self) -> str:
        return self.provenance.get('pattern', 'skill')

    @property
    def resolver_tool(self) -> str:
        """The tool the tool and MCP patterns resolve notations with, as the model sees it; '' for the skill."""
        return self.provenance.get('resolver_tool', '')

    @property
    def turn(self) -> int:
        """Where in the session the case's prompt comes: 1 unless recorded as a session."""
        return self.provenance.get('turn', 1)

    @property
    def session(self) -> str:
        """The kind of session (typical or heavy); '' for a first message."""
        return self.provenance.get('session', '')

    @property
    def body_sha256(self) -> str:
        return self.provenance['body_sha256']


def request_format(request: dict) -> str:
    if request.get('format'):
        return request['format']
    path = request.get('path', '').split('?')[0]
    if path.endswith('/messages'):
        return 'anthropic'
    if path.endswith('/chat/completions'):
        return 'openai'
    raise RunError(f'cannot tell the format of a request to {path!r}')


def shown(path: Path) -> str:
    """A path relative to the repository when it is inside it (always, outside the tests)."""
    return str(path.relative_to(REPO)) if path.is_relative_to(REPO) else str(path)


def load_context(level: str, path: Path) -> Context:
    data = json.loads(path.read_text())
    prov, request = data['provenance'], data['request']
    for key in ('case', 'variant', 'body_sha256'):
        if key not in prov:
            raise RunError(f'{shown(path)}: provenance has no {key}')
    if body_sha256(request['body']) != prov['body_sha256']:
        raise RunError(f'{shown(path)}: body does not match its recorded hash (edited?)')
    return Context(level, path, prov['case'], prov['variant'], request_format(request), request['body'], prov)


def load_contexts(levels: list[str]) -> list[Context]:
    contexts = []
    for level in levels:
        for path in sorted((CONTEXTS / level).glob('*.json')):
            contexts.append(load_context(level, path))
    return contexts


# ── Converting a recorded request to chat messages ───────────────────────────

def text_of(content) -> str:
    """Text of a message content: a string, or a list of content parts / blocks."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return '\n\n'.join(p.get('text', '') for p in content if isinstance(p, dict) and p.get('type') == 'text')
    return ''


def chat_call(name: str, arguments) -> dict:
    """A tool call in the chat format: arguments as an object (the OpenAI format sends a JSON string)."""
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments or '{}')
        except ValueError:
            arguments = {'raw': arguments}
    return {'function': {'name': name, 'arguments': arguments or {}}}


def anthropic_history(messages: list[dict]) -> list[dict]:
    """Messages API history in the chat format: an assistant's tool_use blocks become its tool_calls,
    and each tool_result block a tool message (before any text the same user turn carries). A
    session recorded through a tool or MCP pattern has its earlier calls and results here."""
    out, names = [], {}
    for m in messages:
        content = m.get('content')
        parts = content if isinstance(content, list) else []
        if m['role'] == 'assistant':
            message = {'role': 'assistant', 'content': text_of(content)}
            calls = [p for p in parts if isinstance(p, dict) and p.get('type') == 'tool_use']
            if calls:
                message['tool_calls'] = [chat_call(c['name'], c.get('input')) for c in calls]
                names.update({c.get('id'): c['name'] for c in calls})
            out.append(message)
            continue
        for p in parts:
            if isinstance(p, dict) and p.get('type') == 'tool_result':
                result = p.get('content')
                out.append({'role': 'tool', 'content': result if isinstance(result, str) else text_of(result),
                            'tool_name': names.get(p.get('tool_use_id'), '')})
        out.append({'role': m['role'], 'content': text_of(content)})
    return out


def to_chat(context: Context, keep_tools: bool) -> tuple[list[dict], list[dict]]:
    """(messages as [{role, content: str}], tools in OpenAI function format) for any context."""
    body, messages, tools = context.body, [], []
    if context.format == 'neutral':
        if body.get('system'):
            messages.append({'role': 'system', 'content': body['system']})
        messages += [{'role': m['role'], 'content': m['content']} for m in body['messages']]
        tools = body.get('tools', [])
    elif context.format == 'openai':
        names = {}   # tool call id -> tool name, for the results
        for m in body['messages']:
            role = 'system' if m['role'] == 'developer' else m['role']
            message = {'role': role, 'content': text_of(m.get('content'))}
            if m.get('tool_calls'):
                message['tool_calls'] = [chat_call(c['function']['name'], c['function'].get('arguments'))
                                         for c in m['tool_calls']]
                names.update({c.get('id'): c['function']['name'] for c in m['tool_calls']})
            if role == 'tool':
                message['tool_name'] = names.get(m.get('tool_call_id'), '')
            messages.append(message)
        tools = body.get('tools', [])
    elif context.format == 'anthropic':
        system = text_of(body.get('system')) if not isinstance(body.get('system'), str) else body['system']
        if system:
            messages.append({'role': 'system', 'content': system})
        messages += anthropic_history(body['messages'])
        tools = [{'type': 'function', 'function': {'name': t['name'], 'description': t.get('description', ''),
                                                    'parameters': t.get('input_schema', {})}}
                 for t in body.get('tools', []) if 'name' in t]
    else:
        raise RunError(f'unknown format {context.format}')
    messages = [m for m in messages if m['content'] or m.get('tool_calls') or m['role'] == 'tool']
    if context.resolver_tool:   # the tool and MCP patterns: only their own tool, always
        tools = [t for t in tools if t['function']['name'] == context.resolver_tool]
        if not tools:
            raise RunError(f'{shown(context.path)}: {context.resolver_tool} is not among its tools')
        return late_system_as_user(messages), tools
    return late_system_as_user(messages), (tools if keep_tools else [])



def late_system_as_user(messages: list[dict]) -> list[dict]:
    """Send system messages that come after the start as user messages.

    Claude Code delivers hook output as a system-role message after the user's prompt. Many chat
    templates (Qwen's among them) reject a system message anywhere but first, so on replay every
    later system message becomes a user message with the same text, for every model alike.
    """
    out = []
    for i, m in enumerate(messages):
        late = m['role'] == 'system' and any(x['role'] != 'system' for x in messages[:i])
        out.append({'role': 'user', 'content': m['content']} if late else m)
    return out


TOOL_CALL_TEXT = toolcalls.TOOL_CALL_TEXT


def attempted_tool_call(reply: 'Reply') -> bool:
    """Whether the model tried to call a tool: a real call, one written out as text, or its own block."""
    return toolcalls.attempted(reply.content, reply.tool_calls)


def estimated_tokens_upper_bound(messages: list[dict], tools: list[dict]) -> int:
    chars = sum(len(m['content']) for m in messages) + (len(json.dumps(tools)) if tools else 0)
    return chars // CHARS_PER_TOKEN_LOWER_BOUND + 1


# ── Providers ────────────────────────────────────────────────────────────────

@dataclass
class Reply:
    content: str
    thinking: str = ''
    tool_calls: list = field(default_factory=list)
    prompt_tokens: int | None = None
    output_tokens: int | None = None


def post_json(url: str, payload: dict, headers: dict | None = None) -> dict:
    request = urllib.request.Request(url, data=json.dumps(payload).encode(), method='POST',
                                     headers={'Content-Type': 'application/json', **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return json.load(response)
    except urllib.error.HTTPError as e:
        raise RunError(f'HTTP {e.code}: {e.read().decode(errors="replace")[:300]}') from e
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        raise RunError(f'request failed: {e}') from e


def ollama_chat(model: Model, messages, tools, seed) -> Reply:
    options = {'temperature': model.temperature, 'seed': seed, 'num_ctx': model.num_ctx,
               'num_predict': model.num_predict}
    payload = {'model': model.model, 'messages': messages, 'stream': False, 'options': options}
    if tools:
        payload['tools'] = tools
    if model.think is not None:
        payload['think'] = model.think
    out = post_json(model.endpoint.rstrip('/') + '/api/chat', payload)
    message = out.get('message', {})
    reply = Reply(message.get('content', ''), message.get('thinking', ''), message.get('tool_calls', []),
                  out.get('prompt_eval_count'), out.get('eval_count'))
    if (reply.prompt_tokens or 0) + (reply.output_tokens or 0) >= model.num_ctx:
        raise RunError(f'prompt and reply filled num_ctx ({model.num_ctx}): the context may have been truncated')
    return reply


def plain_messages(messages: list[dict]) -> list[dict]:
    """Messages with only role and content, a tool result sent as user text (no tool-call ids here)."""
    return [{'role': 'user' if m['role'] == 'tool' else m['role'], 'content': m['content']} for m in messages]


def openai_chat(model: Model, messages, tools, seed) -> Reply:
    messages = plain_messages(messages)
    payload = {'model': model.model, 'messages': messages, 'temperature': model.temperature,
               'seed': seed, 'max_tokens': model.num_predict}
    if tools:
        payload['tools'] = tools
    headers = {}
    if model.api_key_env:
        import os  # noqa: PLC0415
        headers['Authorization'] = f'Bearer {os.environ.get(model.api_key_env, "")}'
    out = post_json(model.endpoint.rstrip('/') + '/v1/chat/completions', payload, headers)
    message = out['choices'][0]['message']
    usage = out.get('usage', {})
    return Reply(message.get('content') or '', message.get('reasoning_content', ''), message.get('tool_calls') or [],
                 usage.get('prompt_tokens'), usage.get('completion_tokens'))


def anthropic_chat(model: Model, messages, tools, seed) -> Reply:
    import os  # noqa: PLC0415
    messages = plain_messages(messages)
    leading = bool(messages) and messages[0]['role'] == 'system'
    system = messages[0]['content'] if leading else ''
    rest = messages[1:] if leading else messages
    # The Messages API has no system role after the start: such messages become user text.
    turns = [{'role': 'assistant' if m['role'] == 'assistant' else 'user', 'content': m['content']} for m in rest]
    payload = {'model': model.model, 'max_tokens': model.num_predict, 'temperature': model.temperature,
               'messages': turns}
    if system:
        payload['system'] = system
    if tools:
        payload['tools'] = [{'name': t['function']['name'], 'description': t['function'].get('description', ''),
                             'input_schema': t['function'].get('parameters', {})} for t in tools]
    headers = {'x-api-key': os.environ.get(model.api_key_env or 'ANTHROPIC_API_KEY', ''),
               'anthropic-version': '2023-06-01'}
    out = post_json(model.endpoint.rstrip('/') + '/v1/messages', payload, headers)
    blocks = out.get('content', [])
    usage = out.get('usage', {})
    return Reply(''.join(b.get('text', '') for b in blocks if b.get('type') == 'text'),
                 ''.join(b.get('thinking', '') for b in blocks if b.get('type') == 'thinking'),
                 [b for b in blocks if b.get('type') == 'tool_use'],
                 usage.get('input_tokens'), usage.get('output_tokens'))


PROVIDERS = {'ollama': ollama_chat, 'openai-compatible': openai_chat, 'anthropic': anthropic_chat}


def ollama_digest(model: Model) -> str:
    """The model's manifest digest, from the endpoint's /api/tags."""
    request = urllib.request.Request(model.endpoint.rstrip('/') + '/api/tags')
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            tags = json.load(response)
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        raise RunError(f'{model.name}: endpoint unreachable ({e})') from e
    for m in tags.get('models', []):
        if m.get('name') == model.model or m.get('model') == model.model:
            return m.get('digest', '')
    raise RunError(f'{model.name}: {model.model} is not on its endpoint')


def pin(model: Model) -> None:
    """Fill in or verify the model's digest, so every sample records exactly what was run."""
    if model.provider != 'ollama':
        if not model.digest:
            model.digest = model.model   # an exact model ID is its own pin
        return
    actual = ollama_digest(model)
    if model.digest and model.digest != actual:
        raise RunError(f'{model.name}: digest on the endpoint is {actual[:12]}, models.toml pins '
                       f'{model.digest[:12]}; update models.toml if the change is intended')
    model.digest = actual


# ── Results ──────────────────────────────────────────────────────────────────

def results_path(runner: str, model: Model) -> Path:
    return RESULTS / runner / f'{model.name}.jsonl'


def cell_key(model_digest: str, context_hash: str, case: str, variant: str, tools: bool,
             follow_through: bool = False) -> tuple:
    return (model_digest, context_hash, case, variant, tools, follow_through)


def done_counts(path: Path) -> dict[tuple, int]:
    counts: dict[tuple, int] = {}
    if not path.is_file():
        return counts
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get('error'):
            continue
        key = cell_key(r['model']['digest'], r['context']['body_sha256'], r['case'], r['variant'], r['tools'],
                       'follow_through' in r)
        counts[key] = counts.get(key, 0) + 1
    return counts


def load_tool_failures(level: str) -> dict:
    path = TOOL_FAILURES / f'{level}.json'
    if not path.is_file():
        raise RunError(f'no {shown(path)}: run record.py --dataset us|au --harness {level} --tool-failures (either dataset: the wording depends only on the harness)')
    return json.loads(path.read_text())


def tool_failure_text(failures: dict, name: str) -> str:
    """The harness's own words for a failed call to this tool, with its tools disabled."""
    kind = 'builtin' if name in failures['builtin_tools'] else 'unknown'
    return failures['templates'][kind].replace('{tool}', name)


def failed_tool_results(failures: dict, reply: Reply) -> list[dict]:
    """One tool result per tool the attempt named (an unreadable call is answered as 'unknown')."""
    names = toolcalls.tools_named(reply.content, reply.tool_calls) or ['unknown']
    return [{'role': 'tool', 'content': tool_failure_text(failures, n), 'tool_name': n} for n in names]


RESOLVERS = {'tool': tool_resolve, 'mcp': mcp_resolve}


def call_name(call: dict) -> str:
    return (call.get('function') or {}).get('name') or call.get('name') or ''


def call_notation(call: dict) -> str:
    args = (call.get('function') or {}).get('arguments', call.get('input', {}))
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except ValueError:
            return args
    return str(args.get('notation', '')) if isinstance(args, dict) else str(args)


def split_calls(context: Context, reply: Reply) -> tuple[list[dict], list[dict]]:
    """(calls to the pattern's tool, every other call): only the first are expected."""
    if not context.resolver_tool:
        return [], reply.tool_calls
    ours = [c for c in reply.tool_calls if call_name(c) == context.resolver_tool]
    return ours, [c for c in reply.tool_calls if call_name(c) != context.resolver_tool]


def resolver_results(context: Context, case: casebook.Case, calls: list[dict]) -> tuple[list[dict], list[dict]]:
    """(tool messages answering the calls, a record of each call) from the pattern's own code."""
    messages, made = [], []
    for call in calls:
        notation = call_notation(call)
        result = RESOLVERS[context.pattern](notation, case.database_path, context.provenance.get('instruction', 'off'))
        messages.append({'role': 'tool', 'content': result.text, 'tool_name': context.resolver_tool})
        made.append({'notation': notation, 'ok': result.ok})
    return messages, made


def step_record(reply: Reply, tool_call: bool, duration: float, resolver_calls: list | None = None) -> dict:
    step = {'answer': reply.content, 'thinking': reply.thinking, 'tool_calls': reply.tool_calls,
            'attempted_tool_call': tool_call, 'tools_named': toolcalls.tools_named(reply.content, reply.tool_calls),
            'prompt_tokens': reply.prompt_tokens, 'output_tokens': reply.output_tokens, 'duration_s': round(duration, 2)}
    if resolver_calls is not None:
        step['resolver_calls'] = resolver_calls
    return step


def run_sample(model: Model, context: Context, case: casebook.Case, sample: int, keep_tools: bool,
               run_id: str, runner: str, follow_through: bool = False) -> dict:
    messages, tools = to_chat(context, keep_tools)
    line = {
        'run_id': run_id,
        'time': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'),
        'runner': runner,
        'model': model.identity(),
        'settings': model.settings(seed=sample),
        'context': {'level': context.level, 'file': shown(context.path),
                    'body_sha256': context.body_sha256,
                    'database_content_sha256': context.provenance.get('database_content_sha256', '')},
        'case': context.case,
        'variant': context.variant,
        'pattern': context.pattern,
        'turn': context.turn,
        **({'session': context.session} if context.session else {}),
        'sample': sample,
        'tools': keep_tools,
        'conversion': 'late system messages sent as user messages',
    }
    patterned = bool(context.resolver_tool)
    looping = follow_through or patterned
    start = time.monotonic()
    steps: list[dict] = []
    calls_made: list[dict] = []
    try:
        if patterned and model.provider != 'ollama':
            raise RunError('the tool and MCP patterns are replayed through Ollama only: '
                           'answering their tool calls is written for its chat format')
        failures = load_tool_failures(context.level) if follow_through else None
        while True:
            if model.provider == 'ollama' and estimated_tokens_upper_bound(messages, tools) + model.num_predict > model.num_ctx:
                raise RunError(f'context may not fit num_ctx {model.num_ctx}; raise num_ctx rather than truncate')
            step_start = time.monotonic()
            reply = PROVIDERS[model.provider](model, messages, tools, sample)
            ours, others = split_calls(context, reply)
            tool_call = toolcalls.attempted(reply.content, others)   # a call to anything but the pattern's tool
            resolved, made = resolver_results(context, case, ours) if ours else ([], [])
            calls_made += made
            steps.append(step_record(reply, tool_call, time.monotonic() - step_start, made if patterned else None))
            carry_on = bool(ours) or (follow_through and tool_call)
            if not (carry_on and len(steps) < MAX_STEPS):
                break
            assistant = {'role': 'assistant', 'content': reply.content}
            if reply.tool_calls:
                assistant['tool_calls'] = reply.tool_calls
            failed = failed_tool_results(failures, Reply(reply.content, tool_calls=others)) if tool_call and failures else []
            messages = messages + [assistant] + resolved + failed
    except RunError as e:
        line = {**line, 'error': str(e), 'duration_s': round(time.monotonic() - start, 2)}
        return {**line, 'follow_through': {'max_steps': MAX_STEPS, 'steps': steps}} if looping else line
    unanswered = tool_call or bool(ours)    # the last reply was still a call: no answer
    result = score(case, reply.content, unanswered)
    line = {**line, 'answer': reply.content, 'thinking': reply.thinking, 'tool_calls': reply.tool_calls,
            'attempted_tool_call': tool_call,
            'passed': result.passed, 'failed_checks': list(result.failed),
            'prompt_tokens': sum(s['prompt_tokens'] or 0 for s in steps) if looping else reply.prompt_tokens,
            'output_tokens': sum(s['output_tokens'] or 0 for s in steps) if looping else reply.output_tokens,
            'duration_s': round(time.monotonic() - start, 2), 'error': None}
    if patterned:
        line['resolver'] = {'tool': context.resolver_tool, 'calls': calls_made,
                            'notations_in_prompt': [n for n, _ in find_notations(context.provenance.get('prompt', case.prompt), 'ds')]}
    if looping:
        line['follow_through'] = {'max_steps': MAX_STEPS, 'steps': steps}
        if follow_through:
            line['follow_through']['tool_failures'] = f'eval/tool-failures/{context.level}.json'
    return line


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--model', action='append', required=True, help='a model name from models.toml')
    parser.add_argument('--contexts', default=','.join(LEVELS))
    parser.add_argument('--cases', default='')
    parser.add_argument('--variants', default='')
    parser.add_argument('--turns', default='', help='comma-separated turn positions (1 is a first message)')
    parser.add_argument('--sessions', default='', help='comma-separated kinds of session: typical, heavy')
    parser.add_argument('-n', type=int, default=20, help='samples per cell (default 20)')
    parser.add_argument('--num-ctx', type=int, default=0, help="override the model's num_ctx for this run")
    parser.add_argument('--tools', action='store_true', help='keep tool definitions (the side run)')
    parser.add_argument('--follow-through', action='store_true',
                        help=f'after a tool-call attempt, send back the harness\'s failure and carry on (at most {MAX_STEPS} replies)')
    parser.add_argument('--max-requests', type=int, default=0, help='stop after this many requests')
    parser.add_argument('--dry-run', action='store_true', help='list what would run and exit')
    parser.add_argument('--models-file', type=Path, default=MODELS)
    datasets.add_argument(parser)
    args = parser.parse_args(argv)

    global CONTEXTS, RESULTS
    ds = datasets.select(args.dataset)
    CONTEXTS, RESULTS = CONTEXTS or ds.contexts, RESULTS or ds.results

    try:
        runner, models = load_models(args.models_file)
        chosen = []
        for name in args.model:
            if name not in models:
                raise RunError(f'no model {name!r} in {args.models_file.name}')
            chosen.append(models[name])
            if args.num_ctx:
                chosen[-1].num_ctx = args.num_ctx
        if any(m.provider in PAID_PROVIDERS for m in chosen) and not args.max_requests:
            raise RunError('a paid provider needs an explicit --max-requests')
        levels = [level for level in args.contexts.split(',') if level]
        book = casebook.load()
        cases = {c.id: c for c in book.cases}
        contexts = [c for c in load_contexts(levels)
                    if (not args.cases or c.case in args.cases.split(','))
                    and (not args.variants or c.variant in args.variants.split(','))
                    and (not args.turns or str(c.turn) in args.turns.split(','))
                    and (not args.sessions or c.session in args.sessions.split(','))]
        unknown = {c.case for c in contexts} - set(cases)
        if unknown:
            raise RunError(f'contexts for cases not in cases.toml: {sorted(unknown)}')
        if not contexts:
            raise RunError('no contexts selected')
        if args.follow_through:
            for level in {c.level for c in contexts}:
                load_tool_failures(level)
    except (RunError, casebook.CaseError) as e:
        print(f'error: {e}', file=sys.stderr)
        return 1

    run_id = uuid.uuid4().hex[:12]
    sent = 0
    for model in chosen:
        try:
            pin(model)
        except RunError as e:
            print(f'error: {e}', file=sys.stderr)
            return 1
        out = results_path(runner, model)
        done = done_counts(out)
        todo = [(c, s) for c in contexts for s in range(args.n)
                if s >= done.get(cell_key(model.digest, c.body_sha256, c.case, c.variant, args.tools,
                                          args.follow_through), 0)]
        print(f'{model.name} ({model.digest[:12]}): {len(todo)} samples to run, '
              f'{len(contexts) * args.n - len(todo)} already done', flush=True)
        if args.dry_run:
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        passed = errors = 0
        for i, (context, sample) in enumerate(todo, 1):
            if args.max_requests and sent >= args.max_requests:
                print(f'stopped at --max-requests {args.max_requests}', flush=True)
                return 0
            line = run_sample(model, context, cases[context.case], sample, args.tools, run_id, runner,
                              args.follow_through)
            sent += 1
            with out.open('a') as f:
                f.write(json.dumps(line, ensure_ascii=False) + '\n')
            errors += bool(line['error'])
            passed += bool(line.get('passed'))
            status = 'ERROR ' + line['error'][:80] if line['error'] else ('pass' if line['passed'] else 'FAIL')
            if args.follow_through and not line['error']:
                status += f" after {len(line['follow_through']['steps'])} step(s)"
            print(f'[{i}/{len(todo)}] {context.level} {context.case} {context.variant} #{sample}: {status} '
                  f'({line["duration_s"]}s)', flush=True)
        print(f'{model.name}: {passed} passed, {len(todo) - passed - errors} failed, {errors} errors', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
