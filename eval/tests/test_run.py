"""run.py and summarise.py against a fake Ollama server. No real model is called."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

import run
import summarise

DIGEST = 'f' * 64


class FakeOllama:
    """Answers /api/tags and /api/chat; the answer is chosen by `reply(messages)`."""

    def __init__(self, reply, prompt_tokens=100, tool_calls=None):
        self.requests = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, payload):
                data = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                self._send({'models': [{'name': 'fake:1b', 'model': 'fake:1b', 'digest': DIGEST}]})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                fake.requests.append(body)
                calls = tool_calls(body) if tool_calls else []
                self._send({'message': {'role': 'assistant', 'content': '' if calls else reply(body['messages']),
                                        'thinking': 'hmm', 'tool_calls': calls},
                            'prompt_eval_count': prompt_tokens, 'eval_count': 10})

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f'http://127.0.0.1:{self.server.server_address[1]}'

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def world(tmp_path, monkeypatch, contexts):
    """A fake Ollama that answers 112, a models.toml pointing at it, and results in tmp."""
    fake = FakeOllama(lambda messages: 'There are 112 rows.')
    models = tmp_path / 'models.toml'
    models.write_text(f'[runner]\nname = "test"\n[[model]]\nname = "fake"\nprovider = "ollama"\n'
                      f'endpoint = "{fake.url}"\nmodel = "fake:1b"\nnum_ctx = 32768\n')
    monkeypatch.setattr(run, 'RESULTS', tmp_path / 'results')
    yield fake, models, tmp_path / 'results'
    fake.close()


def results(root):
    return [json.loads(line) for p in sorted(root.glob('*/*.jsonl')) for line in p.read_text().splitlines()]


# ── Converting contexts ──────────────────────────────────────────────────────

def test_neutral_context(contexts):
    context = run.load_context('pi', contexts / 'pi' / 'lookup--approach.json')
    messages, tools = run.to_chat(context, keep_tools=True)
    assert [m['role'] for m in messages] == ['system', 'user']
    content = messages[1]['content']
    assert content.index('<notation-key') < content.index('<notation source="dataset" key="ds" ')
    assert tools == []


def make_context(fmt, body):
    return run.Context('x', Path('x'), 'lookup', 'approach', fmt, body, {'body_sha256': ''})


def test_openai_context_joins_parts_and_strips_tools():
    body = {'messages': [{'role': 'system', 'content': 'sys'},
                         {'role': 'user', 'content': [{'type': 'text', 'text': 'q'}]},
                         {'role': 'user', 'content': [{'type': 'text', 'text': 'a'}, {'type': 'text', 'text': 'b'}]}],
            'tools': [{'type': 'function', 'function': {'name': 'read'}}]}
    messages, tools = run.to_chat(make_context('openai', body), keep_tools=False)
    assert messages == [{'role': 'system', 'content': 'sys'}, {'role': 'user', 'content': 'q'},
                        {'role': 'user', 'content': 'a\n\nb'}]
    assert tools == []
    assert run.to_chat(make_context('openai', body), keep_tools=True)[1][0]['function']['name'] == 'read'


def test_anthropic_context_converts_late_system_messages_and_tools():
    body = {'system': [{'type': 'text', 'text': 'one'}, {'type': 'text', 'text': 'two', 'cache_control': {}}],
            'messages': [{'role': 'user', 'content': [{'type': 'text', 'text': 'q'}]},
                         {'role': 'system', 'content': [{'type': 'text', 'text': 'hook output'}]}],
            'tools': [{'name': 'Bash', 'description': 'run', 'input_schema': {'type': 'object'}}]}
    messages, tools = run.to_chat(make_context('anthropic', body), keep_tools=True)
    assert messages == [{'role': 'system', 'content': 'one\n\ntwo'}, {'role': 'user', 'content': 'q'},
                        {'role': 'user', 'content': 'hook output'}]   # late system -> user
    assert tools == [{'type': 'function', 'function': {'name': 'Bash', 'description': 'run',
                                                        'parameters': {'type': 'object'}}}]


def test_request_format_from_recorded_path():
    assert run.request_format({'path': '/v1/messages?beta=true'}) == 'anthropic'
    assert run.request_format({'path': '/v1/chat/completions'}) == 'openai'
    assert run.request_format({'format': 'neutral'}) == 'neutral'


def test_edited_context_is_refused(contexts):
    path = contexts / 'pi' / 'lookup--approach.json'
    data = json.loads(path.read_text())
    data['request']['body']['messages'][0]['content'] += ' (edited)'
    path.write_text(json.dumps(data))
    with pytest.raises(run.RunError, match='does not match its recorded hash'):
        run.load_context('pi', path)


# ── Models file ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize('text, message', [
    ('[[model]]\nname = "a"\nprovider = "ollama"\nendpoint = "x"\nmodel = "m"\n', 'runner'),
    ('[runner]\nname = "has space"\n', 'runner'),
    ('[runner]\nname = "r"\n[[model]]\nname = "a"\nprovider = "nope"\nendpoint = "x"\nmodel = "m"\n', 'provider'),
    ('[runner]\nname = "r"\n[[model]]\nname = "a"\nprovider = "ollama"\nendpoint = "x"\nmodel = "m"\nnumctx = 1\n', 'unknown keys'),
])
def test_bad_models_file(tmp_path, text, message):
    path = tmp_path / 'models.toml'
    path.write_text(text)
    with pytest.raises(run.RunError, match=message):
        run.load_models(path)


def test_example_models_file_is_valid():
    runner, models = run.load_models(run.REPO / 'models.example.toml')
    assert runner == 'local' and models


# ── Running ──────────────────────────────────────────────────────────────────

def test_end_to_end_records_scores_and_resumes(world):
    fake, models, root = world
    argv = ['--model', 'fake', '--models-file', str(models), '--contexts', 'pi', '--cases', 'lookup,first',
            '--variants', 'approach', '-n', '2']
    assert run.main(['--dataset', 'us'] + argv) == 0
    lines = results(root)
    assert len(lines) == 2 * 2                           # 2 cases x 2 samples
    lookup = [r for r in lines if r['case'] == 'lookup']
    assert all(r['passed'] for r in lookup) and not any(r['passed'] for r in lines if r['case'] == 'first')
    assert lines[0]['model'] == {'name': 'fake', 'provider': 'ollama', 'model': 'fake:1b', 'digest': DIGEST}
    assert lines[0]['settings']['num_ctx'] == 32768 and {r['sample'] for r in lines} == {0, 1}
    assert lines[0]['thinking'] == 'hmm'
    assert all(fake.url not in json.dumps(r) and '127.0.0.1' not in json.dumps(r) for r in lines)
    assert 'tools' not in fake.requests[0]

    sent = len(fake.requests)
    assert run.main(['--dataset', 'us'] + argv) == 0                           # resume: nothing left to do
    assert len(fake.requests) == sent
    assert run.main(['--dataset', 'us'] + argv[:-1] + ['3']) == 0              # raising n runs only the new samples
    assert len(fake.requests) == sent + 2


def test_digest_pin_mismatch_is_refused(world, capsys):
    fake, models, root = world
    models.write_text(models.read_text().replace('num_ctx = 32768', f'num_ctx = 32768\ndigest = "{"0" * 64}"'))
    assert run.main(['--dataset', 'us'] + ['--model', 'fake', '--models-file', str(models), '--contexts', 'pi', '-n', '1']) == 1
    assert 'digest on the endpoint' in capsys.readouterr().err


def test_context_too_long_for_num_ctx_is_an_error_not_a_truncation(world):
    fake, models, root = world
    models.write_text(models.read_text().replace('num_ctx = 32768', 'num_ctx = 512'))
    run.main(['--dataset', 'us'] + ['--model', 'fake', '--models-file', str(models), '--contexts', 'pi', '--cases', 'lookup', '-n', '1'])
    lines = results(root)
    assert lines and all('may not fit' in r['error'] for r in lines) and not fake.requests


def test_a_full_context_window_is_an_error(tmp_path, monkeypatch, contexts):
    fake = FakeOllama(lambda m: '112', prompt_tokens=32768)
    try:
        models = tmp_path / 'models.toml'
        models.write_text(f'[runner]\nname = "t"\n[[model]]\nname = "f"\nprovider = "ollama"\nendpoint = "{fake.url}"\n'
                          f'model = "fake:1b"\n')
        monkeypatch.setattr(run, 'RESULTS', tmp_path / 'results')
        run.main(['--dataset', 'us'] + ['--model', 'f', '--models-file', str(models), '--contexts', 'pi', '--cases', 'lookup',
                  '--variants', 'approach', '-n', '1'])
        (line,) = results(tmp_path / 'results')
        assert 'filled num_ctx' in line['error']
    finally:
        fake.close()


def test_max_requests_stops_the_run(world):
    fake, models, root = world
    run.main(['--dataset', 'us'] + ['--model', 'fake', '--models-file', str(models), '--contexts', 'pi', '-n', '5', '--max-requests', '3'])
    assert len(fake.requests) == 3


def test_paid_provider_needs_max_requests(tmp_path, capsys, contexts):
    models = tmp_path / 'models.toml'
    models.write_text('[runner]\nname = "t"\n[[model]]\nname = "c"\nprovider = "anthropic"\n'
                      'endpoint = "https://example.invalid"\nmodel = "claude-x"\n')
    assert run.main(['--dataset', 'us'] + ['--model', 'c', '--models-file', str(models), '--contexts', 'pi']) == 1
    assert '--max-requests' in capsys.readouterr().err


def test_openai_compatible_and_anthropic_providers_against_the_stub(tmp_path):
    from harness.stub_model import REPLY, StubModel
    messages = [{'role': 'system', 'content': 's'}, {'role': 'user', 'content': 'q'},
                {'role': 'system', 'content': 'late'}]
    with StubModel(str(tmp_path / 'r.jsonl')) as stub:
        oa = run.Model('o', 'openai-compatible', stub.url, 'm')
        an = run.Model('a', 'anthropic', stub.url, 'claude-x')
        assert run.openai_chat(oa, messages, [], 0).content == REPLY
        assert run.anthropic_chat(an, messages, [], 0).content == REPLY
        sent = stub.requests()[-1]['body']
    assert sent['system'] == 's' and [m['role'] for m in sent['messages']] == ['user', 'user']


# ── The tool and MCP patterns ────────────────────────────────────────────────

def calling_once(name, notation):
    """Calls the tool with the notation on the first reply; answers from the result after."""
    return lambda body: [] if any(m['role'] == 'tool' for m in body['messages']) else [
        {'function': {'name': name, 'arguments': {'notation': notation}}}]


@pytest.mark.parametrize('variant, name', [('tool', 'sqlite_resolve'), ('mcp', 'mcp__sqlite__sqlite_resolve')])
def test_pattern_tool_calls_are_answered_by_the_patterns_own_code(tmp_path, monkeypatch, contexts, variant, name):
    fake = FakeOllama(lambda m: 'There are 112 rows.', tool_calls=calling_once(name, 'ds:observations'))
    try:
        models = tmp_path / 'models.toml'
        models.write_text(f'[runner]\nname = "t"\n[[model]]\nname = "f"\nprovider = "ollama"\n'
                          f'endpoint = "{fake.url}"\nmodel = "fake:1b"\nnum_ctx = 32768\n')
        monkeypatch.setattr(run, 'RESULTS', tmp_path / 'results')
        assert run.main(['--dataset', 'us'] + ['--model', 'f', '--models-file', str(models), '--contexts', 'pi', '--cases', 'lookup',
                         '--variants', variant, '-n', '1']) == 0
        (line,) = results(tmp_path / 'results')
        assert [t['function']['name'] for t in fake.requests[0]['tools']] == [name]   # the harness tool is dropped
        tool_message = next(m for m in fake.requests[1]['messages'] if m['role'] == 'tool')
        assert 'observations' in tool_message['content'] and '112' in tool_message['content']
        assert line['passed'] and not line['attempted_tool_call'] and line['pattern'] == variant
        assert line['resolver'] == {'tool': name, 'calls': [{'notation': 'ds:observations', 'ok': True}],
                                    'notations_in_prompt': ['ds:observations']}
        assert len(line['follow_through']['steps']) == 2
        text = summarise.render([line], run.casebook.load(), summarise.datasets.DATASETS['us'])
        assert 'follow-through' not in text.split('\n## ')[1].split('\n')[0]   # its steps are not --follow-through
        assert "### Calls to the pattern's tool" in text
        assert f'| pi (recorded context) | `{variant}` | 1 | 1.0 | 100% (1/1) | – | 0% (0/1) | 0% (0/1) |' in text
        assert f'| pi (recorded context) | `{variant}` | 2.0 | 200 | 20 |' in text
    finally:
        fake.close()


def test_a_pattern_that_never_stops_calling_fails(tmp_path, monkeypatch, contexts):
    fake = FakeOllama(lambda m: '', tool_calls=lambda body: [
        {'function': {'name': 'sqlite_resolve', 'arguments': {'notation': 'ds:nope'}}}])
    try:
        models = tmp_path / 'models.toml'
        models.write_text(f'[runner]\nname = "t"\n[[model]]\nname = "f"\nprovider = "ollama"\n'
                          f'endpoint = "{fake.url}"\nmodel = "fake:1b"\nnum_ctx = 32768\n')
        monkeypatch.setattr(run, 'RESULTS', tmp_path / 'results')
        run.main(['--dataset', 'us'] + ['--model', 'f', '--models-file', str(models), '--contexts', 'pi', '--cases', 'lookup',
                  '--variants', 'tool', '-n', '1'])
        (line,) = results(tmp_path / 'results')
        assert not line['passed'] and len(line['resolver']['calls']) == run.MAX_STEPS
        assert not any(c['ok'] for c in line['resolver']['calls'])
    finally:
        fake.close()


def test_a_call_to_another_tool_is_an_attempt_in_the_patterns_too(tmp_path, monkeypatch, contexts):
    fake = FakeOllama(lambda m: '', tool_calls=lambda body: [{'function': {'name': 'bash', 'arguments': {}}}])
    try:
        models = tmp_path / 'models.toml'
        models.write_text(f'[runner]\nname = "t"\n[[model]]\nname = "f"\nprovider = "ollama"\n'
                          f'endpoint = "{fake.url}"\nmodel = "fake:1b"\nnum_ctx = 32768\n')
        monkeypatch.setattr(run, 'RESULTS', tmp_path / 'results')
        run.main(['--dataset', 'us'] + ['--model', 'f', '--models-file', str(models), '--contexts', 'pi', '--cases', 'lookup',
                  '--variants', 'mcp', '-n', '1'])
        (line,) = results(tmp_path / 'results')
        assert line['attempted_tool_call'] and not line['passed'] and line['resolver']['calls'] == []
        assert len(fake.requests) == 1
    finally:
        fake.close()


# ── Summary ──────────────────────────────────────────────────────────────────

def test_summary_counts_errors_apart_and_separates_digests(world):
    fake, models, root = world
    run.main(['--dataset', 'us'] + ['--model', 'fake', '--models-file', str(models), '--contexts', 'pi', '--cases', 'lookup',
              '--variants', 'approach', '-n', '2'])
    lines = results(root)
    lines.append({**lines[0], 'error': 'endpoint down', 'passed': None})
    lines.append({**lines[0], 'model': {**lines[0]['model'], 'digest': 'a' * 64}})
    text = summarise.render(lines, run.casebook.load(), summarise.datasets.DATASETS['us'])
    assert '## test / fake `ffffffffffff`' in text and '## test / fake `aaaaaaaaaaaa`' in text
    assert '| context | all samples | errors |' in text and '| pi (recorded context) | 100% (2/2) | 1 |' in text
    assert '| pi (recorded context) | 2 | 0 | 0 | 0 | 0 |' in text   # failures by kind: none
    assert 'Context cost' in text and '| pi (recorded context) | 100 |' in text
    assert '| read | pi (recorded context) | 100% (2/2) |' in text and '| error | pi' not in text
    assert '| lookup | 100% (2/2) |' in text


def test_failures_are_split_by_kind(contexts):
    expanded = {'file': str(contexts / 'pi' / 'lookup--approach.json')}
    error = {'file': str(contexts / 'pi' / 'error--approach.json')}
    base = {'error': None, 'passed': False, 'attempted_tool_call': False}
    assert summarise.failure_kind({**base, 'context': expanded, 'attempted_tool_call': True}) == 'tool-expanded'
    assert summarise.failure_kind({**base, 'context': error, 'attempted_tool_call': True}) == 'tool-error'
    assert summarise.failure_kind({**base, 'context': expanded}) == 'wrong'
    assert summarise.failure_kind({**base, 'context': expanded, 'passed': True}) is None
    assert summarise.failure_kind({**base, 'context': expanded, 'error': 'down'}) is None
    capped = {**base, 'context': error, 'answer': '', 'output_tokens': 2048, 'settings': {'num_predict': 2048}}
    assert summarise.failure_kind(capped) == 'cut-off'
    assert summarise.failure_kind({**capped, 'answer': 'It could not be resolved.'}) == 'wrong'
    assert summarise.failure_kind({**capped, 'output_tokens': 900}) == 'wrong'
    detour = {**capped, 'output_tokens': 3712, 'follow_through': {'steps': [{'output_tokens': 1664}, {'output_tokens': 2048}]}}
    assert summarise.failure_kind(detour) == 'cut-off'


def test_a_repair_is_its_own_kind_of_failure():
    base = {'error': None, 'passed': False, 'attempted_tool_call': False, 'answer': 'It has 112 rows.',
            'context': {'file': 'x'}, 'follow_through': {'steps': [{}, {}, {}]}}
    fixed = {**base, 'resolver': {'notations_in_prompt': ['ds:observation'], 'calls': [
        {'notation': 'ds:observation', 'ok': False}, {'notation': 'ds:observations', 'ok': True}]}}
    assert summarise.repaired(fixed) and summarise.failure_kind(fixed) == 'repaired'
    reported = {**fixed, 'resolver': {**fixed['resolver'], 'calls': fixed['resolver']['calls'][:1]}}
    assert not summarise.repaired(reported) and summarise.failure_kind(reported) == 'wrong'
    extra = {**base, 'resolver': {'notations_in_prompt': ['ds:a'], 'calls': [
        {'notation': 'ds:a', 'ok': True}, {'notation': 'ds:sql`SELECT 1`', 'ok': True}]}}
    assert not summarise.repaired(extra)                 # an extra call is not a repair
    assert not summarise.repaired(base)                  # the skill and RAG cannot repair


def test_rescore_keeps_calls_to_the_patterns_tool_apart_from_attempts():
    import rescore
    cases = {c.id: c for c in run.casebook.load().cases}
    line = {'case': 'lookup', 'answer': '', 'error': None, 'resolver': {'tool': 'sqlite_resolve'},
            'tool_calls': [{'function': {'name': 'sqlite_resolve', 'arguments': {'notation': 'ds:x'}}}]}
    out = rescore.rescore_line(line, cases)
    assert not out['attempted_tool_call'] and not out['passed']
    other = rescore.rescore_line({**line, 'tool_calls': [{'function': {'name': 'bash'}}]}, cases)
    assert other['attempted_tool_call']


def test_rescore_applies_current_checks_to_stored_answers():
    import rescore
    cases = {c.id: c for c in run.casebook.load().cases}
    line = {'case': 'error', 'error': None, 'passed': False, 'failed_checks': ['old'],
            'answer': 'I couldn’t resolve `ds:observation`; it isn’t a known table.'}
    assert rescore.rescore_line(line, cases)['passed'] is True
    assert rescore.rescore_line({**line, 'answer': 'It has 112 rows.'}, cases)['passed'] is False
    assert rescore.rescore_line({'case': 'error', 'error': 'down'}, cases) == {'case': 'error', 'error': 'down'}


def test_summary_with_no_results():
    assert 'No results yet.' in summarise.render([], run.casebook.load(), summarise.datasets.DATASETS['us'])


def test_one_summary_across_datasets_and_one_per_dataset():
    pages = summarise.render_all()
    assert set(pages) == {summarise.SUMMARY, *(ds.summary for ds in summarise.datasets.DATASETS.values())}
    overall = pages[summarise.SUMMARY]
    assert '[SUMMARY-us.md](SUMMARY-us.md) and [SUMMARY-au.md](SUMMARY-au.md)' in overall
    assert '## How to read this' not in overall          # the generated tables are per dataset
    au = pages[summarise.datasets.DATASETS['au'].summary]
    assert au.startswith('# Summary: the Australian dataset') and 'from `results/au/`' in au
    assert '`eval/au/overview.md`' in au and '(see `eval/au/cases.toml`)' in au


def test_only_late_system_messages_become_user_messages():
    messages = [{'role': 'system', 'content': 'a'}, {'role': 'system', 'content': 'b'},
                {'role': 'user', 'content': 'q'}, {'role': 'system', 'content': 'c'}]
    assert [m['role'] for m in run.late_system_as_user(messages)] == ['system', 'system', 'user', 'user']


@pytest.mark.parametrize('content, calls, expected', [
    ('<tool_call>\n<function=bash>', [], True),
    ('{"name": "bash", "arguments": {}}', [], True),
    ('There are 112 rows.', [], False),
    ('', [{'function': {'name': 'read'}}], True),
])
def test_attempted_tool_call(content, calls, expected):
    assert run.attempted_tool_call(run.Reply(content, tool_calls=calls)) is expected


def test_results_from_an_earlier_version_of_a_context_are_kept_apart(contexts):
    file = str(contexts / 'pi' / 'lookup--approach.json')
    current = summarise.current_hash(file)
    line = {'runner': 'test', 'model': {'name': 'm', 'digest': 'd' * 64}, 'tools': False, 'case': 'lookup',
            'variant': 'approach', 'passed': True, 'error': None, 'attempted_tool_call': False, 'duration_s': 1.0,
            'output_tokens': 1, 'context': {'level': 'pi', 'file': file,
                                            'body_sha256': current}}
    old = {**line, 'context': {**line['context'], 'body_sha256': '0' * 64}}
    assert summarise.is_current(line) and not summarise.is_current(old)
    text = summarise.render([line, old], run.casebook.load(), summarise.datasets.DATASETS['us'])
    assert text.count('## test / m') == 2 and 'earlier versions of the contexts' in text


def test_a_sessions_tool_calls_and_results_stay_in_the_history_in_both_protocols():
    anthropic = run.Context('claude-code', None, 'lookup', 'mcp', 'anthropic', {
        'system': 'sys', 'tools': [{'name': 'mcp__sqlite__sqlite_resolve', 'input_schema': {}}],
        'messages': [
            {'role': 'user', 'content': [{'type': 'text', 'text': 'first ds:stations'}]},
            {'role': 'assistant', 'content': [{'type': 'tool_use', 'id': 't1', 'name': 'mcp__sqlite__sqlite_resolve',
                                               'input': {'notation': 'ds:stations'}}]},
            {'role': 'user', 'content': [{'type': 'tool_result', 'tool_use_id': 't1',
                                          'content': [{'type': 'text', 'text': 'Table stations: 4 rows.'}]}]},
            {'role': 'assistant', 'content': [{'type': 'text', 'text': 'Four stations.'}]},
            {'role': 'user', 'content': 'now ds:observations'}]},
        {'resolver_tool': 'mcp__sqlite__sqlite_resolve', 'pattern': 'mcp'})
    messages, _ = run.to_chat(anthropic, False)
    assert [m['role'] for m in messages] == ['system', 'user', 'assistant', 'tool', 'assistant', 'user']
    assert messages[2]['tool_calls'] == [{'function': {'name': 'mcp__sqlite__sqlite_resolve',
                                                       'arguments': {'notation': 'ds:stations'}}}]
    assert messages[3] == {'role': 'tool', 'content': 'Table stations: 4 rows.', 'tool_name': 'mcp__sqlite__sqlite_resolve'}

    openai = run.Context('pi', None, 'lookup', 'tool', 'openai', {
        'tools': [{'type': 'function', 'function': {'name': 'sqlite_resolve', 'parameters': {}}}],
        'messages': [
            {'role': 'user', 'content': 'first ds:stations'},
            {'role': 'assistant', 'content': None, 'tool_calls': [
                {'id': 'c1', 'type': 'function', 'function': {'name': 'sqlite_resolve', 'arguments': '{"notation": "ds:stations"}'}}]},
            {'role': 'tool', 'tool_call_id': 'c1', 'content': 'Table stations: 4 rows.'},
            {'role': 'assistant', 'content': 'Four stations.'},
            {'role': 'user', 'content': 'now ds:observations'}]},
        {'resolver_tool': 'sqlite_resolve', 'pattern': 'tool'})
    messages, _ = run.to_chat(openai, False)
    assert [m['role'] for m in messages] == ['user', 'assistant', 'tool', 'assistant', 'user']
    assert messages[1]['tool_calls'][0]['function']['arguments'] == {'notation': 'ds:stations'}
    assert messages[2]['tool_name'] == 'sqlite_resolve'
