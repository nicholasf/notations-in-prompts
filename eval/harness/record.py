#!/usr/bin/env python3
"""
record.py — record the request a real harness sends for one prompt, with dataset-skill's hooks
installed, against a stub model.

    python3 eval/harness/record.py --harness pi|claude-code --prompt "..." \
        [--db data/ghcn.sqlite] [--no-hint] [--instruction] --out eval/contexts/pi/x.json [--keep]

For one prompt this:
  1. builds a throwaway world in a new directory under /tmp: its own HOME, the harness's own
     config dir, a copy of the database, and dataset-skill linked in from this repository,
  2. installs the hooks there (Claude Code settings.json; the pi extension),
  3. starts stub_model.py and runs the real harness, headless, against it,
  4. takes the request whose messages contain the prompt, checks that the hint and the expanded
     forms are where they should be (in the messages, never the system prompt),
  5. replaces the world's path, this repository's path and the real home directory with fixed
     placeholders, so recordings are the same from run to run and carry no local path, and
     writes the request with its provenance,
  6. runs scan_personal.py on the result and deletes it if anything is found.

Your real HOME and harness config are never read or written. No real model is called.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))

from scan_personal import scan_paths  # noqa: E402
from stub_model import MODEL, StubModel  # noqa: E402

PLACEHOLDER = '/tmp/world'
HOME_PLACEHOLDER = '/home/user'   # harnesses name their own install paths, under the real HOME
HINT_MARKER = '[dataset] ds:<table>'
BLOCK_MARKER = '<skill-notation skill="dataset">'
TIMEOUT = int(os.environ.get('RECORD_TIMEOUT', '180'))
STRIPPED_ENV = ('ANTHROPIC_', 'CLAUDE_', 'OPENAI_', 'PI_', 'DATASET_SKILL_', 'GIT_')


# ── World ────────────────────────────────────────────────────────────────────

def build_world(root: Path, db: Path, hint: bool, instruction: bool) -> dict[str, str]:
    """Create the world; return the environment every harness runs in."""
    for d in ('home', 'work', 'skills', 'data'):
        (root / d).mkdir()
    (root / 'skills' / 'dataset-skill').symlink_to(REPO / 'dataset-skill')
    shutil.copy(db, root / 'data' / db.name)

    env = {k: v for k, v in os.environ.items() if not k.startswith(STRIPPED_ENV)}
    env.update({
        'HOME': str(root / 'home'),
        'DATASET_SKILL_HOME': str(root / 'skills' / 'dataset-skill'),
        'DATASET_SKILL_DB': str(root / 'data' / db.name),
        'DATASET_SKILL_HINT': '1' if hint else '0',
        'DATASET_SKILL_INSTRUCTION': '1' if instruction else '0',
    })
    return env


def hook_command(env: dict[str, str], event: str) -> str:
    src = Path(env['DATASET_SKILL_HOME']) / 'src'
    return f'PYTHONPATH="{src}" python3 -m dataset_skill hook {event} --format claude'


def setup_claude(root: Path, url: str, env: dict[str, str]):
    config = root / 'claude-config'
    config.mkdir()
    settings = {'hooks': {
        name: [{'hooks': [{'type': 'command', 'command': hook_command(env, event)}]}]
        for name, event in (('SessionStart', 'session-start'), ('UserPromptSubmit', 'prompt'))}}
    (config / 'settings.json').write_text(json.dumps(settings, indent=2))
    env = {**env,
           'CLAUDE_CONFIG_DIR': str(config),
           'ANTHROPIC_BASE_URL': url,
           'ANTHROPIC_API_KEY': 'stub-key',
           'DISABLE_TELEMETRY': '1',
           'DISABLE_AUTOUPDATER': '1',
           'CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC': '1'}
    return (lambda prompt: ['claude', '-p', prompt]), env


def setup_pi(root: Path, url: str, env: dict[str, str]):
    agent = root / 'pi-agent'
    (agent / 'extensions').mkdir(parents=True)
    (agent / 'extensions' / 'dataset.ts').symlink_to(
        Path(env['DATASET_SKILL_HOME']) / 'hooks' / 'pi' / 'dataset.ts')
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
    return (lambda prompt: ['pi', '-p', '--no-session', '--no-skills', '--no-context-files',
                            '--provider', 'stub', '--model', MODEL, prompt]), env


HARNESSES = {'claude-code': ('claude', setup_claude), 'pi': ('pi', setup_pi)}


# ── Inspecting the request ───────────────────────────────────────────────────

def main_request(requests: list[dict], prompt: str) -> dict | None:
    """The last model request whose messages include the user's prompt."""
    found = [r for r in requests if isinstance(r['body'], dict) and r['body'].get('messages')
             and prompt in json.dumps(r['body']['messages'])]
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


def check(body: dict, hint: bool, expect_blocks: bool) -> list[str]:
    problems = []
    hint_at, blocks_at = locate(body, HINT_MARKER), locate(body, BLOCK_MARKER)
    if bool(hint_at) != hint:
        problems.append('hint ' + ('missing' if hint else 'present although switched off'))
    if bool(blocks_at) != expect_blocks:
        problems.append('expanded forms ' + ('missing' if expect_blocks else 'unexpected'))
    if 'system' in blocks_at:
        problems.append('expanded forms landed in the system prompt')
    return problems


def anonymise(value, replacements: list[tuple[str, str]]):
    text = json.dumps(value)
    for old, new in replacements:
        text = text.replace(json.dumps(old)[1:-1], json.dumps(new)[1:-1])
    return json.loads(text)


def content_hash(db: Path) -> str:
    with sqlite3.connect(f'file:{db}?mode=ro', uri=True) as con:
        return hashlib.sha256('\n'.join(con.iterdump()).encode()).hexdigest()


def harness_version(binary: str, env: dict[str, str]) -> str:
    out = subprocess.run([binary, '--version'], env=env, stdin=subprocess.DEVNULL,
                         capture_output=True, text=True, timeout=60)
    return (out.stdout or out.stderr).strip().splitlines()[0] if (out.stdout or out.stderr) else 'unknown'


# ── Recording ────────────────────────────────────────────────────────────────

class RecordError(Exception):
    pass


def record(harness: str, prompt: str, db: Path, hint: bool, instruction: bool, keep: bool = False) -> dict:
    binary, setup = HARNESSES[harness]
    if shutil.which(binary) is None:
        raise RecordError(f'{binary} not found on PATH')

    from dataset_skill.notation import find_notations  # noqa: PLC0415 - needs the skill on sys.path
    expect_blocks = bool(find_notations(prompt))

    root = Path(tempfile.mkdtemp(prefix='dataset-world-', dir='/tmp'))
    try:
        env = build_world(root, db, hint, instruction)
        with StubModel(str(root / 'requests.jsonl')) as stub:
            command, env = setup(root, stub.url, env)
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
        problems = check(request['body'], hint, expect_blocks)
        if problems:
            raise RecordError('; '.join(problems))

        request = anonymise(request, [(str(root), PLACEHOLDER), (str(REPO), PLACEHOLDER + '/repo'),
                                      (os.path.expanduser('~'), HOME_PLACEHOLDER)])
        body_hash = hashlib.sha256(json.dumps(request['body'], sort_keys=True).encode()).hexdigest()
        return {
            'provenance': {
                'harness': harness,
                'harness_version': version,
                'recorded_on': dt.date.today().isoformat(),
                'prompt': prompt,
                'hint': hint,
                'instruction': instruction,
                'database': db.name,
                'database_content_sha256': content_hash(db),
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


def write_recording(recording: dict, out: Path) -> None:
    """Write a recording, then scan it; a recording with personal details is deleted."""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(recording, indent=2, ensure_ascii=False) + '\n')
    findings = scan_paths([str(out)])
    if findings:
        out.unlink()
        raise RecordError('personal details found, recording deleted:\n' + '\n'.join(map(str, findings)))


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--harness', choices=sorted(HARNESSES), required=True)
    parser.add_argument('--prompt', required=True)
    parser.add_argument('--db', type=Path, default=REPO / 'data' / 'ghcn.sqlite')
    parser.add_argument('--no-hint', action='store_true')
    parser.add_argument('--instruction', action='store_true')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--keep', action='store_true', help='keep the world directory for inspection')
    args = parser.parse_args(argv)

    sys.path.insert(0, str(REPO / 'dataset-skill' / 'src'))
    try:
        recording = record(args.harness, args.prompt, args.db.resolve(), not args.no_hint,
                           args.instruction, args.keep)
        write_recording(recording, args.out)
    except RecordError as e:
        print(f'error: {e}', file=sys.stderr)
        return 1
    print(f"{args.out}  body sha256 {recording['provenance']['body_sha256']}")
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
