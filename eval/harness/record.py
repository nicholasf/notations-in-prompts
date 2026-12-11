#!/usr/bin/env python3
"""
record.py — record the request a real harness sends for one prompt, with the skill's hooks
installed, against a stub model.

    python3 eval/harness/record.py --dataset us|au --harness pi|claude-code|hermes --prompt "..." \
        [--db data/{id}/ghcn.sqlite] [--declaration described|patterns|off] [--instruction off|link|role] \
        --out eval/{id}/contexts/pi/x.json [--raw-out x.http] [--keep]

For one prompt this:
  1. builds a throwaway world in a new directory under /tmp: its own HOME, the harness's own
     config dir, a copy of the database, and the skill (dataset/skill) linked in from this repository,
  2. installs the hooks there (Claude Code settings.json; the pi extension; Hermes config.yaml),
  3. starts stub_model.py and runs the real harness, headless, against it,
  4. takes the request whose messages contain the prompt, checks that the <notation-key>
     declaration and the <notation> blocks are there exactly when they should be, and in
     the messages, never the system prompt,
  5. replaces the world's path, this repository's path and the real home directory with fixed
     placeholders, so recordings are the same from run to run and carry no local path, and
     writes the request with its provenance,
  6. runs scan_personal.py on the result and deletes it if anything is found.

With --raw-out it also writes the same request as the harness sent it: the HTTP request line,
headers and body, byte for byte, with none of the above applied (no world placeholder, no
normalised ids, no provenance, no re-encoding), except for one visible change: the real home
directory becomes RAW_HOME_PLACEHOLDER, and Content-Length is corrected to match. Beside it goes a
copy for reading, <name>.pretty.http: the same request line and headers, and the body's JSON
indented, keys in the order sent. Both are scanned, but kept whatever is found: the findings are
printed and the exit status is 1, and the files must not be committed as they are.

With --tool-failures it records instead what the harness sends back when the model calls a tool
while the harness's tools are disabled (the replay removes tools, so this is the failure the model
would meet): the stub scripts one call to a built-in tool and one to an unknown name, and the
harness's wording for each, with the built-in tool names, is written to
eval/tool-failures/<harness>.json. run.py --follow-through sends that wording back.

With --sessions it records each case asked later in a session instead (eval/{id}/sessions.toml):
the earlier turns go through the real harness one by one, the stub answering each with its
scripted reply, then the case's prompt, and the request for that last turn is kept. Each harness
runs a session its own way: pi takes every prompt in one process, Claude Code reads them as
stream-json in one process, and Hermes runs one `hermes chat -q` per turn with --continue. The
recording is checked to hold every earlier prompt and reply in order, the declaration, and the
blocks of the last turn exactly when its prompt has a notation. For a stale case the database
changes while the stub answers the turn before the last.

Your real HOME and harness config are never read or written. No real model is called.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

from provenance import body_sha256, database_sha256  # noqa: E402
from scan_personal import scan_paths  # noqa: E402
from stub_model import MODEL, StubModel  # noqa: E402

PLACEHOLDER = '/tmp/world'
HOME_PLACEHOLDER = '/home/user'   # harnesses name their own install paths, under the real HOME
RAW_HOME_PLACEHOLDER = '/home/REDACTED-HOME-DIRECTORY'   # in raw requests: meant to be seen as a change
DECLARATION_MARKER = '<notation-key source="dataset" key="ds">'
BLOCK_MARKER = '<notation source="dataset" key="ds" ref='
TIMEOUT = int(os.environ.get('RECORD_TIMEOUT', '180'))
STRIPPED_ENV = ('ANTHROPIC_', 'CLAUDE_', 'OPENAI_', 'PI_', 'HERMES_', 'DATASET_SKILL_', 'SQLITE_', 'GIT_', 'ENABLE_TOOL_SEARCH')
RESOLVER_TOOL = 'sqlite_resolve'
RAG_MARKER = '<retrieved-context>'
RAG_EMBED_VARIABLE = 'EVAL_RAG_OLLAMA'   # the Ollama server that embeds each message, for the RAG pattern
MCP_SERVER = 'sqlite'
MCP_PYTHON = REPO / 'dataset' / 'mcp' / '.venv' / 'bin' / 'python'


# ── World ────────────────────────────────────────────────────────────────────

def build_world(root: Path, db: Path, declaration: str, instruction: str) -> dict[str, str]:
    """Create the world; return the environment every harness runs in."""
    for d in ('home', 'work', 'skills', 'data'):
        (root / d).mkdir()
    (root / 'skills' / 'dataset-skill').symlink_to(REPO / 'dataset' / 'skill')
    (root / 'skills' / 'sqlite-tool').symlink_to(REPO / 'dataset' / 'tool')
    (root / 'skills' / 'sqlite-mcp').symlink_to(REPO / 'dataset' / 'mcp')
    (root / 'skills' / 'sqlite-rag').symlink_to(REPO / 'dataset' / 'rag')
    shutil.copy(db, root / 'data' / db.name)
    if rag_index(db).is_file():
        shutil.copy(rag_index(db), root / 'data' / rag_index(db).name)

    env = {k: v for k, v in os.environ.items() if not k.startswith(STRIPPED_ENV)}
    env.update({
        'HOME': str(root / 'home'),
        'DATASET_SKILL_HOME': str(root / 'skills' / 'dataset-skill'),
        'DATASET_SKILL_DB': str(root / 'data' / db.name),
        'DATASET_SKILL_DECLARATION': declaration,
        'DATASET_SKILL_INSTRUCTION': instruction,
        'SQLITE_TOOL_HOME': str(root / 'skills' / 'sqlite-tool'),
        'SQLITE_TOOL_DB': str(root / 'data' / db.name),
        'SQLITE_TOOL_INSTRUCTION': instruction if instruction in ('off', 'role') else 'off',
        'SQLITE_RAG_HOME': str(root / 'skills' / 'sqlite-rag'),
        'SQLITE_RAG_INDEX': str(root / 'data' / rag_index(db).name),
    })
    return env


def rag_index(db: Path) -> Path:
    """The RAG pattern's index of a database: built beside it (data/README.md)."""
    return db.with_name(db.stem + '.rag-index.json')


def rag_env(env: dict[str, str]) -> dict[str, str]:
    """The RAG pattern needs its index and an embedding server for each message."""
    if not Path(env['SQLITE_RAG_INDEX']).is_file():
        raise RecordError(f"no RAG index {Path(env['SQLITE_RAG_INDEX']).name}: build it (dataset/rag/README.md)")
    if not os.environ.get(RAG_EMBED_VARIABLE):
        raise RecordError(f'{RAG_EMBED_VARIABLE} is not set: the Ollama server with nomic-embed-text')
    return {**env, 'SQLITE_RAG_OLLAMA': os.environ[RAG_EMBED_VARIABLE]}


def rag_hook_command(env: dict[str, str], fmt: str) -> str:
    return f'PYTHONPATH="{Path(env["SQLITE_RAG_HOME"]) / "src"}" python3 -m sqlite_rag hook --format {fmt}'


def mcp_server(root: Path, env: dict[str, str]) -> dict:
    """The MCP pattern's server as a harness's MCP config names it: its own venv's python."""
    if not MCP_PYTHON.is_file():
        raise RecordError('no dataset/mcp/.venv: create it (see dataset/mcp/README.md) to record the MCP pattern')
    home = root / 'skills' / 'sqlite-mcp'
    return {'command': str(home / '.venv' / 'bin' / 'python'), 'args': ['-m', 'sqlite_mcp'],
            'env': {'PYTHONPATH': str(home / 'src'), 'SQLITE_MCP_DB': env['SQLITE_TOOL_DB'],
                    'SQLITE_MCP_INSTRUCTION': env['SQLITE_TOOL_INSTRUCTION']}}


def hook_command(env: dict[str, str], event: str) -> str:
    src = Path(env['DATASET_SKILL_HOME']) / 'src'
    return f'PYTHONPATH="{src}" python3 -m dataset_skill hook {event} --format claude'


TOOL_FAILURES = HERE.parent / 'tool-failures'
CONTEXTS: Path | None = None   # main() sets it from --dataset; tests point it at their own
TOOL_PLACEHOLDER = '{tool}'
SHELL_TOOL = {'claude-code': 'Bash', 'pi': 'bash', 'hermes': 'terminal'}
UNKNOWN_TOOL = 'zz_no_such_tool'
# Hermes has no switch for no tools; the homeassistant toolset is empty unless Home Assistant is set up
DISABLE_TOOLS = {'claude-code': ['--tools='], 'pi': ['--no-tools'], 'hermes': ['-t', 'homeassistant']}


def setup_claude(root: Path, url: str, env: dict[str, str], pattern: str = 'skill'):
    """The skill: its two hooks in settings.json. MCP: the server in --mcp-config, and no hooks.
    RAG: its prompt hook. Claude Code takes custom tools only through MCP, so it has no tool pattern."""
    if pattern == 'tool':
        raise RecordError('Claude Code has no tool pattern: it takes custom tools only through MCP')
    config = root / 'claude-config'
    config.mkdir()
    settings = {'hooks': {
        name: [{'hooks': [{'type': 'command', 'command': hook_command(env, event)}]}]
        for name, event in (('SessionStart', 'session-start'), ('UserPromptSubmit', 'prompt'))}} if pattern == 'skill' else {}
    if pattern == 'rag':
        env = rag_env(env)
        settings = {'hooks': {'UserPromptSubmit': [{'hooks': [
            {'type': 'command', 'command': rag_hook_command(env, 'claude'), 'timeout': 60}]}]}}
    flags = []
    if pattern == 'mcp':
        (root / 'mcp.json').write_text(json.dumps({'mcpServers': {MCP_SERVER: mcp_server(root, env)}}, indent=2))
        flags = ['--mcp-config', str(root / 'mcp.json'), '--strict-mcp-config']
        # By default Claude Code defers MCP tools behind its ToolSearch tool rather than declaring
        # them to the model; this declares them, as pi's direct exposure does.
        env = {**env, 'ENABLE_TOOL_SEARCH': 'false'}
    (config / 'settings.json').write_text(json.dumps(settings, indent=2))
    env = {**env,
           'CLAUDE_CONFIG_DIR': str(config),
           'ANTHROPIC_BASE_URL': url,
           'ANTHROPIC_API_KEY': 'stub-key',
           'DISABLE_TELEMETRY': '1',
           'DISABLE_AUTOUPDATER': '1',
           'CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC': '1'}
    return (lambda prompt, *more: ['claude', '-p', *flags, *more, prompt]), env


def setup_pi(root: Path, url: str, env: dict[str, str], pattern: str = 'skill'):
    """The skill: its extension. The tool: the tool's extension. MCP: the server in mcp.json, with
    direct exposure (pi's default would not declare its tools to the model). RAG: its extension."""
    agent = root / 'pi-agent'
    (agent / 'extensions').mkdir(parents=True)
    if pattern == 'skill':
        (agent / 'extensions' / 'dataset.ts').symlink_to(
            Path(env['DATASET_SKILL_HOME']) / 'harnesses' / 'pi' / 'dataset.ts')
    elif pattern == 'tool':
        (agent / 'extensions' / 'sqlite-tool.ts').symlink_to(
            Path(env['SQLITE_TOOL_HOME']) / 'harnesses' / 'pi' / 'sqlite-tool.ts')
    elif pattern == 'mcp':
        (agent / 'mcp.json').write_text(json.dumps(
            {'mcpServers': {MCP_SERVER: {**mcp_server(root, env), 'exposure': 'direct'}}}, indent=2))
    elif pattern == 'rag':
        env = rag_env(env)
        (agent / 'extensions' / 'sqlite-rag.ts').symlink_to(
            Path(env['SQLITE_RAG_HOME']) / 'harnesses' / 'pi' / 'sqlite-rag.ts')
    (agent / 'models.json').write_text(json.dumps({'providers': {'stub': {
        'baseUrl': url + '/v1',
        'api': 'openai-completions',
        'apiKey': 'stub-key',
        'compat': {'supportsDeveloperRole': False},
        'models': [{'id': MODEL}],
    }}}))
    env = {**env,
           'PI_CODING_AGENT_DIR': str(agent),
           'PI_OFFLINE': '1',
           'PI_SKIP_VERSION_CHECK': '1',
           'PI_TELEMETRY': '0'}
    return (lambda prompt, *flags: ['pi', '-p', '--no-session', '--no-skills', '--no-context-files',
                                    '--provider', 'stub', '--model', MODEL, *flags, prompt]), env


def setup_hermes(root: Path, url: str, env: dict[str, str], pattern: str = 'skill'):
    """Hermes reads ~/.hermes/config.yaml: a custom provider at the stub, the two hooks on
    pre_llm_call, accepted without the first-use prompt, and no tirith download."""
    if pattern != 'skill':
        raise RecordError('Hermes is deferred: only the skill pattern is recorded through it')
    hermes_home = Path(env['HOME']) / '.hermes'
    hermes_home.mkdir(parents=True, exist_ok=True)
    hook = Path(env['DATASET_SKILL_HOME']) / 'harnesses' / 'hermes' / 'hook.sh'
    (hermes_home / 'config.yaml').write_text(
        'model:\n'
        '  provider: custom\n'
        f'  default: {MODEL}\n'
        f'  base_url: {url}/v1\n'
        '  api_key: stub-key\n'
        'hooks_auto_accept: true\n'
        # Hermes otherwise downloads its tirith command scanner on every start, into a new
        # /tmp/tirith-install-* directory that a short run leaves behind (18 MB each)
        'security:\n'
        '  tirith_enabled: false\n'
        'hooks:\n'
        '  pre_llm_call:\n'
        f'    - command: {hook} session-start\n'
        f'    - command: {hook} prompt\n')
    env = {**env, 'HERMES_ACCEPT_HOOKS': '1'}
    return (lambda prompt, *flags: ['hermes', *flags, '-z', prompt]), env


HARNESSES = {'claude-code': ('claude', setup_claude), 'pi': ('pi', setup_pi), 'hermes': ('hermes', setup_hermes)}


# ── Inspecting the request ───────────────────────────────────────────────────

def main_request(requests: list[dict], prompt: str) -> dict | None:
    """The last model request whose messages include the user's prompt."""
    escaped = json.dumps(prompt)[1:-1]   # compare in the same JSON-escaped form (a backslash is doubled)
    found = [r for r in requests if isinstance(r['body'], dict) and r['body'].get('messages')
             and escaped in json.dumps(r['body']['messages'])]
    return found[-1] if found else None


def locate(body: dict, marker: str) -> list[str]:
    """Where a marker appears: 'system' (the leading system prompt) or 'messages[i]:<role>'."""
    marker = json.dumps(marker)[1:-1]   # compare in the same JSON-escaped form as the body
    places = []
    if marker in json.dumps(body.get('system', '')):
        places.append('system')
    seen_user = False
    for i, message in enumerate(body.get('messages', [])):
        role = message.get('role', '?')
        if marker in json.dumps(message):
            leading = role in ('system', 'developer') and not seen_user
            places.append('system' if leading else f'messages[{i}]:{role}')
        seen_user = seen_user or role == 'user'
    return places


def resolver_tool(pattern: str) -> str:
    """The name the model sees for the pattern's tool: MCP tools are named mcp__<server>__<tool>."""
    return {'tool': RESOLVER_TOOL, 'mcp': f'mcp__{MCP_SERVER}__{RESOLVER_TOOL}'}.get(pattern, '')


def check_pattern(body: dict, pattern: str) -> list[str]:
    """The tool and MCP patterns add nothing to the context, and their tool is declared. RAG adds
    its retrieved block, after the user's message, and nothing of the skill's."""
    problems = check(body, declaration=False, expect_blocks=False)
    if pattern == 'rag':
        retrieved_at = locate(body, RAG_MARKER)
        if not retrieved_at:
            problems.append('retrieved block missing')
        elif 'system' in retrieved_at:
            problems.append('retrieved block landed in the system prompt')
        return problems
    if resolver_tool(pattern) not in tool_names(body):
        problems.append(f'{resolver_tool(pattern)} is not among the declared tools {tool_names(body)}')
    return problems


def check(body: dict, declaration: bool, expect_blocks: bool) -> list[str]:
    problems = []
    declared_at, blocks_at = locate(body, DECLARATION_MARKER), locate(body, BLOCK_MARKER)
    if bool(declared_at) != declaration:
        problems.append('declaration ' + ('missing' if declaration else 'present although switched off'))
    if bool(blocks_at) != expect_blocks:
        problems.append('blocks ' + ('missing' if expect_blocks else 'unexpected'))
    for name, places in (('declaration', declared_at), ('blocks', blocks_at)):
        if 'system' in places:
            problems.append(f'{name} landed in the system prompt')
    return problems


def mangled(path: str) -> str:
    """A path as Claude Code spells it in project directory names: each non-alphanumeric a dash."""
    return re.sub(r'[^A-Za-z0-9]', '-', path)


ZERO_USER_ID = json.dumps({'device_id': '0' * 64, 'account_uuid': '',
                           'session_id': '00000000-0000-0000-0000-000000000000'}, separators=(',', ':'))


def normalise_ids(body: dict) -> dict:
    """Replace per-run random IDs the model never sees (Claude Code's metadata.user_id)."""
    if isinstance(body.get('metadata'), dict) and 'user_id' in body['metadata']:
        body = {**body, 'metadata': {**body['metadata'], 'user_id': ZERO_USER_ID}}
    return body


def anonymise(value, replacements: list[tuple[str, str]]):
    text = json.dumps(value)
    for old, new in replacements:
        text = text.replace(json.dumps(old)[1:-1], json.dumps(new)[1:-1])
    return json.loads(text)


def redact_raw_home(raw: bytes, home: str) -> bytes:
    """A raw HTTP request with the home directory replaced by RAW_HOME_PLACEHOLDER, and its
    Content-Length corrected for the new body. Nothing else in it changes."""
    head, sep, body = raw.partition(b'\r\n\r\n')
    home_path = re.compile(re.escape(home.encode()) + rb'(?![^/"\\\s])')   # /home/a, not /home/ab
    head, body = (home_path.sub(RAW_HOME_PLACEHOLDER.encode(), part) for part in (head, body))
    head = re.sub(rb'(?im)^(content-length:[ \t]*)\d+', lambda m: m.group(1) + str(len(body)).encode(), head)
    return head + sep + body


def pretty_raw(raw: bytes) -> str:
    """A raw request for reading: request line and headers as sent (LF line ends), then the body's
    JSON indented two spaces, keys in the order sent, non-ASCII kept."""
    head, _, body = raw.partition(b'\r\n\r\n')
    text = json.dumps(json.loads(body), indent=2, ensure_ascii=False) if body else ''
    return head.decode().replace('\r\n', '\n') + '\n\n' + text + '\n'


def pretty_path(raw_out: Path) -> Path:
    return raw_out.with_name(raw_out.stem + '.pretty' + raw_out.suffix)


def harness_version(binary: str, env: dict[str, str]) -> str:
    out = subprocess.run([binary, '--version'], env=env, stdin=subprocess.DEVNULL,
                         capture_output=True, text=True, timeout=60)
    return (out.stdout or out.stderr).strip().splitlines()[0] if (out.stdout or out.stderr) else 'unknown'


# ── Recording ────────────────────────────────────────────────────────────────

class RecordError(Exception):
    pass


def rag_provenance(db: Path) -> dict:
    index = json.loads(rag_index(db).read_text())
    return {'index': rag_index(db).name, 'model': index['model'], 'digest': index['digest'],
            'chunks': len(index['chunks']), 'top_k': 5}


def record(harness: str, prompt: str, db: Path, declaration: str, instruction: str, keep: bool = False,
           pattern: str = 'skill', raw_out: Path | None = None) -> dict:
    binary, setup = HARNESSES[harness]
    if shutil.which(binary) is None:
        raise RecordError(f'{binary} not found on PATH')

    from dataset_skill.notation import find_notations  # noqa: PLC0415 - needs the skill on sys.path
    expect_blocks = bool(find_notations(prompt))

    root = Path(tempfile.mkdtemp(prefix='dataset-world-', dir='/tmp'))
    try:
        env = build_world(root, db, declaration, instruction)
        raw_dir = str(root / 'raw') if raw_out else None
        with StubModel(str(root / 'requests.jsonl'), raw_dir=raw_dir) as stub:
            command, env = setup(root, stub.url, env, pattern)
            version = harness_version(binary, env)
            try:
                # stdin closed: in -p mode pi reads piped stdin as more prompt and would wait
                proc = subprocess.run(command(prompt), cwd=root / 'work', env=env, stdin=subprocess.DEVNULL,
                                      capture_output=True, text=True, timeout=TIMEOUT)
            except subprocess.TimeoutExpired as e:
                seen = sorted({r['path'] for r in stub.requests()}) or ['none']
                tail = ((e.stderr or b'') if isinstance(e.stderr, bytes) else (e.stderr or '').encode())[-300:]
                raise RecordError(f'{harness} timed out after {TIMEOUT}s (requests: {", ".join(seen)}); '
                                  f'stderr: {tail.decode(errors="replace").strip()}') from e
            requests = stub.requests()

        request = main_request(requests, prompt)
        if request is None:
            paths = sorted({r['path'] for r in requests}) or ['none']
            raise RecordError(f'no request contained the prompt (requests: {", ".join(paths)}); '
                              f'exit {proc.returncode}: {(proc.stderr or proc.stdout).strip()[-300:]}')
        problems = (check(request['body'], declaration != 'off', expect_blocks) if pattern == 'skill'
                    else check_pattern(request['body'], pattern))
        if env.get('SQLITE_RAG_OLLAMA') and env['SQLITE_RAG_OLLAMA'] in json.dumps(request):
            problems.append('the embedding server address is in the request')
        if problems:
            raise RecordError('; '.join(problems))
        if raw_out:
            index = next(i for i, r in enumerate(requests) if r is request)
            raw_out.parent.mkdir(parents=True, exist_ok=True)
            raw = redact_raw_home(stub.raw(index), os.path.expanduser('~'))
            raw_out.write_bytes(raw)
            pretty_path(raw_out).write_text(pretty_raw(raw))

        home = os.path.expanduser('~')
        request = anonymise(request, [(str(root), PLACEHOLDER), (str(REPO), PLACEHOLDER + '/repo'),
                                      (home, HOME_PLACEHOLDER), (mangled(str(root)), mangled(PLACEHOLDER)),
                                      (mangled(str(REPO)), mangled(PLACEHOLDER + '/repo')),
                                      (mangled(home), mangled(HOME_PLACEHOLDER))])
        request = {**request, 'body': normalise_ids(request['body'])}
        body_hash = body_sha256(request['body'])
        return {
            'provenance': {
                'harness': harness,
                'harness_version': version,
                'recorded_on': dt.date.today().isoformat(),
                'prompt': prompt,
                'pattern': pattern,
                **({'resolver_tool': resolver_tool(pattern)} if pattern in ('tool', 'mcp') else {}),
                **({'retrieval': rag_provenance(db)} if pattern == 'rag' else {}),
                'declaration': declaration,
                'instruction': instruction,
                'database': db.name,
                'database_content_sha256': database_sha256(db),
                'world_placeholder': PLACEHOLDER,
                'home_placeholder': HOME_PLACEHOLDER,
                'body_sha256': body_hash,
            },
            'request': request,
        }
    finally:
        if keep:
            print(f'world kept in {root}', file=sys.stderr)
        else:
            shutil.rmtree(root, ignore_errors=True)


# ── Sessions ─────────────────────────────────────────────────────────────────

def run_session(harness: str, root: Path, env: dict[str, str], prompts: list[str], command=None,
                allow: str = '') -> None:
    """Run every prompt through the harness as one session, the way that harness continues one."""
    def run(cmd, **kw):
        return subprocess.run(cmd, cwd=root / 'work', env=env, capture_output=True, text=True,
                              timeout=TIMEOUT * len(prompts), **kw)

    if harness == 'pi':   # one process, the prompts in order
        proc = run(['pi', '-p', '--no-session', '--no-skills', '--no-context-files', '--provider', 'stub',
                    '--model', MODEL, *prompts], stdin=subprocess.DEVNULL)
        if proc.returncode:
            raise RecordError(f'pi exited {proc.returncode}: {proc.stderr.strip()[-300:]}')
    elif harness == 'claude-code':   # one process, each prompt sent after the last turn's result
        base = command('')[:-1] if command else ['claude', '-p']   # the setup's flags (an MCP config), no prompt
        if allow:   # in -p mode Claude Code refuses an MCP tool it has not been allowed to use
            base += ['--allowedTools', allow]
        proc = subprocess.Popen([*base, '--input-format', 'stream-json', '--output-format',
                                 'stream-json', '--verbose'], cwd=root / 'work', env=env, text=True,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        watchdog = threading.Timer(TIMEOUT * len(prompts), proc.kill)   # a stuck session ends the read below
        watchdog.start()
        try:
            for i, prompt in enumerate(prompts, 1):
                if proc.poll() is not None:
                    raise RecordError(f'claude ended (or timed out) before turn {i}')
                proc.stdin.write(json.dumps({'type': 'user', 'message': {'role': 'user', 'content': prompt}}) + '\n')
                proc.stdin.flush()
                for line in proc.stdout:
                    if json.loads(line).get('type') == 'result':
                        break
                else:
                    raise RecordError(f'claude ended before turn {i}: {proc.stderr.read().strip()[-300:]}')
            proc.stdin.close()
            proc.wait(timeout=TIMEOUT)
        finally:
            watchdog.cancel()
            if proc.poll() is None:
                proc.kill()
    elif harness == 'hermes':   # one process per turn, continuing the session
        for i, prompt in enumerate(prompts, 1):
            proc = run(['hermes', 'chat', '-Q', *(['--continue'] if i > 1 else []), '-q', prompt],
                       stdin=subprocess.DEVNULL)
            if proc.returncode:
                raise RecordError(f'hermes turn {i} exited {proc.returncode}: {proc.stderr.strip()[-300:]}')
    else:
        raise RecordError(f'no session driver for {harness}')


def in_order(text: str, parts: list[str]) -> str | None:
    """The first part not found after the previous one in the JSON text, or None if all are in order."""
    at = 0
    for part in parts:
        found = text.find(json.dumps(part)[1:-1], at)
        if found < 0:
            return part
        at = found
    return None


def session_replies(prompts: list[str], replies: list[str], before_reply, calls_for=None, tool: str = ''):
    """The stub's reply function for a session: a request gets the reply of the turn whose prompt is
    the newest session prompt in its messages. A prompt asked twice is told apart by how often it
    is in the messages. before_reply(turn) runs before a turn's reply (turns count from 1).

    For the tool and MCP patterns, calls_for(prompt) gives the notations a model would resolve:
    every earlier turn first calls `tool` once for each, one call a request, and gives its reply
    once every call has a result. The last turn gets no calls: its first request is the one
    recorded, and the replay makes the calls."""
    def reply_for(body):
        if not isinstance(body, dict):
            return None
        messages = body.get('messages', [])
        users = [i for i, m in enumerate(messages) if m.get('role') == 'user'
                 and any(json.dumps(p)[1:-1] in json.dumps(m) for p in prompts)]
        if not users:
            return None
        at = users[-1]
        newest = json.dumps(messages[at])
        prompt = max((p for p in set(prompts) if json.dumps(p)[1:-1] in newest), key=len)
        seen = json.dumps(messages[:at + 1]).count(json.dumps(prompt)[1:-1])
        turns = [i for i, p in enumerate(prompts, 1) if p == prompt]
        turn = turns[min(seen, len(turns)) - 1]
        if calls_for and turn < len(prompts):
            wanted = calls_for(prompt)
            made = sum(tool_calls_in(m) for m in messages[at + 1:] if m.get('role') == 'assistant')
            if made < len(wanted):
                return {'tool': tool, 'input': {'notation': wanted[made]}, 'id': f'call_{turn}_{made}'}
        before_reply(turn)
        return replies[turn - 1]
    return reply_for


def tool_calls_in(message: dict) -> int:
    """How many tool calls an assistant message makes, in either protocol (a harness may merge
    several calls into one message)."""
    calls = len(message.get('tool_calls') or [])
    if isinstance(message.get('content'), list):
        calls += sum(1 for part in message['content'] if isinstance(part, dict) and part.get('type') == 'tool_use')
    return calls


def tool_results(body: dict) -> int:
    """How many tool results the request's history holds, in either protocol."""
    count = 0
    for message in body.get('messages', []):
        if message.get('role') == 'tool':
            count += 1
        elif isinstance(message.get('content'), list):
            count += sum(1 for part in message['content'] if isinstance(part, dict) and part.get('type') == 'tool_result')
    return count


def newest_turn(body: dict) -> dict:
    """The body cut to the messages after the last assistant message."""
    messages = body.get('messages', [])
    last = max((i for i, m in enumerate(messages) if m.get('role') == 'assistant'), default=-1)
    return {'messages': messages[last + 1:]}


def record_session(harness: str, turns: list, prompt: str, db: Path, declaration: str, instruction: str,
                   final_db: Path | None = None, keep: bool = False, pattern: str = 'skill') -> dict:
    """Record the request for the last turn of a session: the earlier turns (prompt, reply), then prompt.

    Each pattern builds its history its own way: the skill's blocks, the tool or MCP pattern's
    calls and results, RAG's retrieved blocks."""
    binary, setup = HARNESSES[harness]
    if shutil.which(binary) is None:
        raise RecordError(f'{binary} not found on PATH')
    from dataset_skill.notation import find_notations  # noqa: PLC0415
    prompts = [t.prompt for t in turns] + [prompt]
    replies = [t.reply for t in turns] + [REPLY_LAST]

    def calls_for(text):
        return [n for n, _ in find_notations(text)]

    root = Path(tempfile.mkdtemp(prefix='dataset-world-', dir='/tmp'))
    try:
        env = build_world(root, db, declaration, instruction)
        world_db, world_index = Path(env['DATASET_SKILL_DB']), Path(env['SQLITE_RAG_INDEX'])

        def before_reply(turn):
            if final_db and turn == len(prompts) - 1:   # stale: the data changes before the last turn
                shutil.copy(final_db, world_db)
                if rag_index(final_db).is_file():
                    shutil.copy(rag_index(final_db), world_index)

        reply_for = session_replies(prompts, replies, before_reply,
                                    calls_for if pattern in ('tool', 'mcp') else None, resolver_tool(pattern))
        with StubModel(str(root / 'requests.jsonl'), reply_for=reply_for) as stub:
            command, env = setup(root, stub.url, env, pattern)
            version = harness_version(binary, env)
            try:
                run_session(harness, root, env, prompts, command, resolver_tool(pattern) if pattern == 'mcp' else '')
            except subprocess.TimeoutExpired as e:
                raise RecordError(f'{harness} timed out') from e
            requests = stub.requests()

        found = [r for r in requests if isinstance(r['body'], dict) and r['body'].get('messages')
                 and json.dumps(prompt)[1:-1] in json.dumps(newest_turn(r['body']))
                 and json.dumps(prompts[0])[1:-1] in json.dumps(r['body']['messages'])]
        if not found:
            raise RecordError(f'no request held the last prompt with the session before it ({len(requests)} requests)')
        request = found[-1]
        body = request['body']
        text = json.dumps(body['messages'])
        missing = in_order(text, [p for t in turns for p in (t.prompt, t.reply)] + [prompt])
        if missing:
            raise RecordError(f'the session history is missing or out of order at {missing[:60]!r}')
        declared = text.count(json.dumps(DECLARATION_MARKER)[1:-1])
        if pattern == 'skill':
            problems = check(newest_turn(body), False, bool(find_notations(prompt)))
            problems = [p for p in problems if not p.startswith('declaration')]
            if (declaration != 'off') != bool(declared):
                problems.append('declaration ' + ('missing' if declaration != 'off' else 'present although switched off'))
            if 'system' in locate(body, DECLARATION_MARKER) + locate(body, BLOCK_MARKER):
                problems.append('declaration or blocks landed in the system prompt')
        else:
            problems = check(body, False, False)   # nothing of the skill's anywhere
            if pattern == 'rag':
                if not locate(newest_turn(body), RAG_MARKER):
                    problems.append('retrieved block missing from the last turn')
                if 'system' in locate(body, RAG_MARKER):
                    problems.append('retrieved block landed in the system prompt')
                if env.get('SQLITE_RAG_OLLAMA') and env['SQLITE_RAG_OLLAMA'] in json.dumps(request):
                    problems.append('the embedding server address is in the request')
            else:
                if resolver_tool(pattern) not in tool_names(body):
                    problems.append(f'{resolver_tool(pattern)} is not among the declared tools {tool_names(body)}')
                expected = sum(len(calls_for(t.prompt)) for t in turns)
                if tool_results(body) != expected:
                    problems.append(f'{tool_results(body)} tool results in the history, expected {expected}')
        if problems:
            raise RecordError('; '.join(problems))

        home = os.path.expanduser('~')
        request = anonymise(request, [(str(root), PLACEHOLDER), (str(REPO), PLACEHOLDER + '/repo'),
                                      (home, HOME_PLACEHOLDER), (mangled(str(root)), mangled(PLACEHOLDER)),
                                      (mangled(str(REPO)), mangled(PLACEHOLDER + '/repo')),
                                      (mangled(home), mangled(HOME_PLACEHOLDER))])
        request = {**request, 'body': normalise_ids(request['body'])}
        return {
            'provenance': {
                'harness': harness,
                'harness_version': version,
                'recorded_on': dt.date.today().isoformat(),
                'prompt': prompt,
                'pattern': pattern,
                **({'resolver_tool': resolver_tool(pattern)} if pattern in ('tool', 'mcp') else {}),
                **({'retrieval': rag_provenance(final_db or db)} if pattern == 'rag' else {}),
                'turn': len(prompts),
                'earlier_turns_sha256': body_sha256([[t.prompt, t.reply] for t in turns]),
                'declarations_in_request': declared,
                'declaration': declaration,
                'instruction': instruction,
                'database': (final_db or db).name,
                'database_content_sha256': database_sha256(final_db or db),
                **({'earlier_database': db.name, 'earlier_database_content_sha256': database_sha256(db)}
                   if final_db else {}),
                'world_placeholder': PLACEHOLDER,
                'home_placeholder': HOME_PLACEHOLDER,
                'body_sha256': body_sha256(request['body']),
            },
            'request': request,
        }
    finally:
        if keep:
            print(f'world kept in {root}', file=sys.stderr)
        else:
            shutil.rmtree(root, ignore_errors=True)


REPLY_LAST = 'stub reply'


def record_sessions(harness: str, only: set[str] | None = None, positions: set[int] | None = None,
                    kinds: set[str] | None = None) -> int:
    """Record every case x variant at every session position, in both kinds of session, into
    eval/{id}/contexts/<harness>/{case}--{variant}--{kind}{position}.json."""
    import casebook  # noqa: PLC0415
    book = casebook.load()
    sessions = casebook.load_sessions(book)
    contexts = CONTEXTS
    failures = 0
    for kind in casebook.KINDS:
        if kinds and kind not in kinds:
            continue
        for position in sessions.positions:
            if positions and position not in positions:
                continue
            for case, variant in book.cells(sessions=True):
                name = f'{case.id}--{variant.id}--{kind}{position}'
                if not variant.in_context(harness) or (only and case.id not in only and name not in only
                                                          and variant.id not in only):
                    continue
                out = contexts / harness / f'{name}.json'
                turns, earlier_db = sessions.earlier(case, position, kind)
                final_db = case.database_path if earlier_db != case.database else None
                try:
                    recording = record_session(harness, turns, case.prompt, book.database(earlier_db),
                                               variant.declaration, variant.instruction, final_db,
                                               pattern=variant.pattern)
                    recording['provenance'] = {'context': harness, 'case': case.id, 'variant': variant.id,
                                               'session': kind, **recording['provenance']}
                    write_recording(recording, out)
                    print(f"{out.relative_to(REPO)}  {recording['provenance']['body_sha256'][:12]}", flush=True)
                except RecordError as e:
                    failures += 1
                    print(f'FAIL {name}: {e}', file=sys.stderr, flush=True)
    return 1 if failures else 0


def tool_result_text(body: dict) -> str | None:
    """The text of the last tool result in a request, in either protocol."""
    for message in reversed(body.get('messages', [])):
        if message.get('role') == 'tool':
            content = message.get('content')
            return content if isinstance(content, str) else ''.join(p.get('text', '') for p in content or [])
        for part in message.get('content') or [] if isinstance(message.get('content'), list) else []:
            if isinstance(part, dict) and part.get('type') == 'tool_result':
                content = part.get('content')
                return content if isinstance(content, str) else ''.join(p.get('text', '') for p in content or [])
    return None


def tool_names(body: dict) -> list[str]:
    return sorted(t.get('name') or (t.get('function') or {}).get('name', '') for t in body.get('tools') or [])


def capture_tool_failures(harness: str, db: Path) -> dict:
    """What the harness sends back for a tool call when its tools are disabled, and its built-in tools."""
    binary, setup = HARNESSES[harness]
    if shutil.which(binary) is None:
        raise RecordError(f'{binary} not found on PATH')
    prompt = 'What is in the working directory?'

    versions = []

    def run(script: list, flags: list[str]) -> list[dict]:
        root = Path(tempfile.mkdtemp(prefix='dataset-world-', dir='/tmp'))
        try:
            env = build_world(root, db, declaration='off', instruction='off')
            with StubModel(str(root / 'requests.jsonl'), script=script) as stub:
                command, env = setup(root, stub.url, env)
                versions.append(harness_version(binary, env))
                subprocess.run(command(prompt, *flags), cwd=root / 'work', env=env, stdin=subprocess.DEVNULL,
                               capture_output=True, text=True, timeout=TIMEOUT)
                return [r['body'] for r in stub.requests() if isinstance(r['body'], dict) and r['body'].get('messages')]
        finally:
            shutil.rmtree(root, ignore_errors=True)

    templates = {}
    for kind, name in (('builtin', SHELL_TOOL[harness]), ('unknown', UNKNOWN_TOOL)):
        bodies = run([{'tool': name, 'input': {'command': 'ls'}}, 'done'], DISABLE_TOOLS[harness])
        text = tool_result_text(bodies[-1]) if len(bodies) > 1 else None
        if not text or name not in text:
            raise RecordError(f'{harness}: no tool result naming {name} came back')
        templates[kind] = text.replace(name, TOOL_PLACEHOLDER)
    builtin = tool_names(run(['done'], [])[0])
    if SHELL_TOOL[harness] not in builtin:
        raise RecordError(f'{harness}: {SHELL_TOOL[harness]} is not among its tools {builtin}')
    return {
        'provenance': {'harness': harness, 'harness_version': versions[0],
                       'recorded_on': dt.date.today().isoformat(),
                       'method': f'tools disabled ({" ".join(DISABLE_TOOLS[harness])}); the stub called '
                                 f'{SHELL_TOOL[harness]} and {UNKNOWN_TOOL}; built-in tools from a run with tools on'},
        'role': 'tool',
        'templates': templates,
        'builtin_tools': builtin,
    }


def write_recording(recording: dict, out: Path) -> None:
    """Write a recording, then scan it; a recording with personal details is deleted."""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(recording, indent=2, ensure_ascii=False) + '\n')
    findings = scan_paths([str(out)])
    if findings:
        out.unlink()
        raise RecordError('personal details found, recording deleted:\n' + '\n'.join(map(str, findings)))


def record_all(harness: str, only: set[str] | None = None) -> int:
    """Record every case x variant in cases.toml into eval/{id}/contexts/<harness>/."""
    import casebook  # noqa: PLC0415
    failures = 0
    for case, variant in casebook.load().cells():
        name = f'{case.id}--{variant.id}'
        if not variant.in_context(harness) or (only and case.id not in only and name not in only
                                                  and variant.id not in only):
            continue
        out = CONTEXTS / harness / f'{name}.json'
        try:
            recording = record(harness, case.prompt, case.database_path, variant.declaration, variant.instruction,
                               pattern=variant.pattern)
            recording['provenance'] = {'context': harness, 'case': case.id, 'variant': variant.id,
                                       **recording['provenance']}
            write_recording(recording, out)
            print(f"{out.relative_to(REPO)}  {recording['provenance']['body_sha256'][:12]}", flush=True)
        except RecordError as e:
            failures += 1
            print(f'FAIL {name}: {e}', file=sys.stderr, flush=True)
    return 1 if failures else 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--harness', choices=sorted(HARNESSES), required=True)
    parser.add_argument('--all', action='store_true',
                        help='record every case x variant in cases.toml into eval/{id}/contexts/<harness>/')
    parser.add_argument('--sessions', action='store_true',
                        help='record every case later in a session, at the positions in eval/{id}/sessions.toml')
    parser.add_argument('--positions', default='', help='with --sessions: comma-separated turn positions')
    parser.add_argument('--kinds', default='', help='with --sessions: typical, heavy or both (default both)')
    parser.add_argument('--only', default='', help='with --all or --sessions: comma-separated case ids or names')
    parser.add_argument('--tool-failures', action='store_true',
                        help='record what the harness sends back for a tool call when its tools are disabled')
    parser.add_argument('--prompt')
    parser.add_argument('--db', type=Path, help="with --prompt: the database (default the dataset's ghcn.sqlite)")
    parser.add_argument('--declaration', choices=('described', 'patterns', 'off'), default='described')
    parser.add_argument('--instruction', choices=('off', 'link', 'role'), default='off')
    parser.add_argument('--out', type=Path)
    parser.add_argument('--raw-out', type=Path,
                        help='with --prompt: also write the request as the harness sent it (HTTP; only the home directory replaced)')
    parser.add_argument('--keep', action='store_true', help='keep the world directory for inspection')
    sys.path.insert(0, str(HERE.parent))
    import datasets  # noqa: PLC0415
    datasets.add_argument(parser)
    args = parser.parse_args(argv)

    global CONTEXTS
    ds = datasets.select(args.dataset)
    CONTEXTS = CONTEXTS or ds.contexts
    args.db = args.db or ds.data / 'ghcn.sqlite'

    sys.path.insert(0, str(REPO / 'dataset' / 'skill' / 'src'))
    if args.sessions:
        return record_sessions(args.harness, set(filter(None, args.only.split(','))) or None,
                               {int(p) for p in args.positions.split(',') if p} or None,
                               set(filter(None, args.kinds.split(','))) or None)
    if args.all:
        return record_all(args.harness, set(filter(None, args.only.split(','))) or None)
    if args.tool_failures:
        try:
            out = TOOL_FAILURES / f'{args.harness}.json'
            write_recording(capture_tool_failures(args.harness, args.db.resolve()), out)
        except RecordError as e:
            print(f'error: {e}', file=sys.stderr)
            return 1
        print(out.relative_to(REPO))
        return 0
    if not args.prompt or not args.out:
        parser.error('--prompt and --out are required without --all')
    try:
        recording = record(args.harness, args.prompt, args.db.resolve(), args.declaration,
                           args.instruction, args.keep, raw_out=args.raw_out)
        write_recording(recording, args.out)
    except RecordError as e:
        print(f'error: {e}', file=sys.stderr)
        return 1
    print(f"{args.out}  body sha256 {recording['provenance']['body_sha256']}")
    if args.raw_out:
        print(args.raw_out)
        print(pretty_path(args.raw_out))
        findings = scan_paths([str(args.raw_out), str(pretty_path(args.raw_out))])
        if findings:
            print(f'warning: {args.raw_out} (or its .pretty copy) holds personal details; '
                  'do not commit them as they are:', file=sys.stderr)
            for finding in findings:
                print(f'  {finding}', file=sys.stderr)
            return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
