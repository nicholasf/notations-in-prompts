"""Tests for the recorder's pure parts and the personal-details scanner. No harness is run.

Fake secrets and addresses are built from pieces so that scanning the repository stays clean.
"""

import json
import os
import subprocess
import urllib.request
from pathlib import Path

import pytest

from harness import record, scan_personal
from harness.stub_model import REPLY, StubModel

REPO = Path(__file__).resolve().parents[2]


# ── Scanner ──────────────────────────────────────────────────────────────────

def scan(text, extra=()):
    terms = scan_personal.machine_terms() + [('forbidden term', scan_personal.word(t)) for t in extra]
    return [f.kind for f in scan_personal.scan_text(text, 'x', terms)]


def test_catches_the_home_directory_and_username():
    home = os.path.expanduser('~')
    kinds = scan(f'Main documentation: {home}/.local/share/thing/README.md')
    assert 'home directory' in kinds


def test_catches_email_addresses_but_allows_harness_attribution():
    assert scan('contact someone.real' + '@' + 'example.org today') == ['email address']
    assert scan('Co-Authored-By: Claude <noreply@anthropic.com>') == []


def test_catches_secrets():
    assert 'Anthropic API key' in scan('key ' + 'sk-ant-' + 'api03-abcdefghijklmnop')
    assert 'GitHub token' in scan('ghp_' + 'a' * 36)
    assert scan('-----BEGIN OPENSSH ' + 'PRIVATE KEY-----') == ['private key']


def test_local_terms_are_whole_words_and_case_insensitive():
    assert scan('ssh to Marsh01 now', extra=['marsh01']) == ['forbidden term']
    assert scan('an alcove', extra=['cove']) == []


def test_clean_text_has_no_findings():
    assert scan('Primary working directory: /tmp/world/work\nPlatform: linux') == []


def test_local_terms_file(tmp_path):
    path = tmp_path / 'scan.local.toml'
    path.write_text('forbid = ["alpha", "  "]\n')
    assert scan_personal.local_terms(path) == ['alpha']
    assert scan_personal.local_terms(tmp_path / 'absent.toml') == []


def test_main_exit_status(tmp_path, capsys):
    clean, dirty = tmp_path / 'clean.json', tmp_path / 'dirty.json'
    clean.write_text('{"a": "nothing here"}')
    dirty.write_text(json.dumps({'a': os.path.expanduser('~') + '/secret'}))
    assert scan_personal.main([str(clean)]) == 0
    assert scan_personal.main([str(clean), str(dirty)]) == 1
    assert 'dirty.json:1: home directory' in capsys.readouterr().out


# ── Recorder ─────────────────────────────────────────────────────────────────

BODY = {
    'system': [{'type': 'text', 'text': 'You are a harness.'}],
    'messages': [
        {'role': 'user', 'content': 'How many rows in ds:t?'},
        {'role': 'system', 'content': '<notation-key source="dataset" key="ds">...</notation-key>\n'
                                      '<notation source="dataset" key="ds" ref="ds:t">...'},
    ],
}


def test_locate_distinguishes_the_system_prompt_from_later_system_messages():
    assert record.locate(BODY, record.BLOCK_MARKER) == ['messages[1]:system']
    assert record.locate(BODY, 'You are a harness') == ['system']
    leading = {'messages': [{'role': 'system', 'content': 'x ' + record.DECLARATION_MARKER}, {'role': 'user', 'content': 'q'}]}
    assert record.locate(leading, record.DECLARATION_MARKER) == ['system']


def test_check():
    assert record.check(BODY, declaration=True, expect_blocks=True) == []
    assert record.check(BODY, declaration=False, expect_blocks=True) == ['declaration present although switched off']
    assert record.check(BODY, declaration=True, expect_blocks=False) == ['blocks unexpected']
    in_system = {'system': record.DECLARATION_MARKER + record.BLOCK_MARKER, 'messages': [{'role': 'user', 'content': 'q'}]}
    assert record.check(in_system, True, True) == ['declaration landed in the system prompt',
                                                    'blocks landed in the system prompt']
    old_block = {'messages': [{'role': 'user', 'content': '<notation source="dataset">'}]}
    assert record.check(old_block, False, True) == ['blocks missing']   # a block without key= is not one


def test_check_pattern_wants_its_tool_declared_and_nothing_added():
    plain = {'messages': [{'role': 'user', 'content': 'q'}],
             'tools': [{'type': 'function', 'function': {'name': 'mcp__sqlite__sqlite_resolve'}}]}
    assert record.resolver_tool('tool') == 'sqlite_resolve'
    assert record.check_pattern(plain, 'mcp') == []
    assert record.check_pattern({**plain, 'tools': [{'name': 'Bash'}]}, 'mcp') == [
        "mcp__sqlite__sqlite_resolve is not among the declared tools ['Bash']"]
    assert record.check_pattern({**BODY, 'tools': [{'name': 'sqlite_resolve'}]}, 'tool') == [
        'declaration present although switched off', 'blocks unexpected']


def test_check_pattern_wants_the_retrieved_block_after_the_message_for_rag():
    retrieved = {'messages': [{'role': 'user', 'content': 'q'}, {'role': 'user', 'content': record.RAG_MARKER + '…'}]}
    assert record.check_pattern(retrieved, 'rag') == []
    assert record.check_pattern({'messages': [{'role': 'user', 'content': 'q'}]}, 'rag') == ['retrieved block missing']
    in_system = {'system': record.RAG_MARKER, 'messages': [{'role': 'user', 'content': 'q'}]}
    assert record.check_pattern(in_system, 'rag') == ['retrieved block landed in the system prompt']


def test_rag_needs_its_index_and_an_embedding_server(tmp_path, monkeypatch):
    monkeypatch.delenv(record.RAG_EMBED_VARIABLE, raising=False)
    with pytest.raises(record.RecordError, match='no RAG index'):
        record.rag_env({'SQLITE_RAG_INDEX': str(tmp_path / 'none.json')})
    (tmp_path / 'i.json').write_text('{}')
    with pytest.raises(record.RecordError, match=record.RAG_EMBED_VARIABLE):
        record.rag_env({'SQLITE_RAG_INDEX': str(tmp_path / 'i.json')})
    monkeypatch.setenv(record.RAG_EMBED_VARIABLE, 'http://embed')
    assert record.rag_env({'SQLITE_RAG_INDEX': str(tmp_path / 'i.json')})['SQLITE_RAG_OLLAMA'] == 'http://embed'
    assert all(record.rag_index(record.REPO / 'data' / ds / 'ghcn.sqlite').is_file() for ds in ('us', 'au'))


def test_patterns_are_recorded_only_where_they_exist(tmp_path):
    with pytest.raises(record.RecordError, match='only through MCP'):
        record.setup_claude(tmp_path, 'http://stub', {}, 'tool')
    with pytest.raises(record.RecordError, match='deferred'):
        record.setup_hermes(tmp_path, 'http://stub', {}, 'mcp')


def test_main_request_is_the_last_one_containing_the_prompt():
    requests = [{'path': '/v1/models', 'body': None},
                {'path': '/a', 'body': {'messages': [{'role': 'user', 'content': 'title for: q1'}]}},
                {'path': '/b', 'body': {'messages': [{'role': 'user', 'content': 'q1'}]}},
                {'path': '/c', 'body': {'messages': [{'role': 'user', 'content': 'other'}]}}]
    assert record.main_request(requests, 'q1')['path'] == '/b'
    assert record.main_request(requests, 'absent') is None


def test_anonymise_replaces_paths_inside_json_strings():
    value = {'text': 'cwd: /tmp/dataset-world-abc/work and "/home/me/x"'}
    out = record.anonymise(value, [('/tmp/dataset-world-abc', '/tmp/world'), ('/home/me', '/home/user')])
    assert out == {'text': 'cwd: /tmp/world/work and "/home/user/x"'}


def test_stub_records_and_replies(tmp_path):
    path = tmp_path / 'requests.jsonl'
    with StubModel(str(path)) as stub:
        req = urllib.request.Request(stub.url + '/v1/chat/completions', method='POST',
                                     data=json.dumps({'model': 'm', 'messages': []}).encode(),
                                     headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(req) as response:
            reply = json.load(response)
        assert reply['choices'][0]['message']['content'] == REPLY
        assert stub.requests()[0]['body'] == {'model': 'm', 'messages': []}


def test_stub_saves_each_request_exactly_as_it_arrived(tmp_path):
    """Byte for byte, headers and all, one numbered file per request."""
    import http.client
    import socket
    bodies = [b'{"model":"m",  "messages":[],"note":"spacing and key order kept"}',
              b'{"messages":[{"role":"user","content":"caf\\u00e9"}],"model":"m"}']
    with StubModel(str(tmp_path / 'requests.jsonl'), raw_dir=str(tmp_path / 'raw')) as stub:
        sent = []
        for body in bodies:
            request = (b'POST /v1/chat/completions?x=1 HTTP/1.1\r\nHost: stub\r\n'
                       b'X-Odd-Case:  two spaces\r\nContent-Type: application/json\r\n'
                       b'Content-Length: ' + str(len(body)).encode() + b'\r\n\r\n' + body)
            with socket.create_connection(stub.server.server_address) as sock:
                sock.sendall(request)
                response = http.client.HTTPResponse(sock)
                response.begin()
                response.read()
            sent.append(request)
        assert [stub.raw(i) for i in range(2)] == sent
        assert [r['body']['model'] for r in stub.requests()] == ['m', 'm']


def test_raw_requests_only_have_the_home_directory_replaced():
    body = b'{"docs":"/home/someone/.local/pi/README.md","keep":"/home/someoneelse"}'
    raw = b'POST /v1/x HTTP/1.1\r\ncontent-length: ' + str(len(body)).encode() + b'\r\nx-a:  b\r\n\r\n' + body
    out = record.redact_raw_home(raw, '/home/someone')
    head, _, new_body = out.partition(b'\r\n\r\n')
    assert new_body == body.replace(b'/home/someone/', record.RAW_HOME_PLACEHOLDER.encode() + b'/', 1)
    assert head == b'POST /v1/x HTTP/1.1\r\ncontent-length: ' + str(len(new_body)).encode() + b'\r\nx-a:  b'


def test_a_pretty_raw_request_indents_the_body_and_keeps_key_order():
    raw = b'POST /v1/x HTTP/1.1\r\nB: 2\r\nA: 1\r\n\r\n{"z":1,"a":{"t":"caf\\u00e9\\nnext"}}'
    assert record.pretty_raw(raw) == ('POST /v1/x HTTP/1.1\nB: 2\nA: 1\n\n'
                                      '{\n  "z": 1,\n  "a": {\n    "t": "caf\u00e9\\nnext"\n  }\n}\n')
    assert record.pretty_path(Path('d/x.http')) == Path('d/x.pretty.http')


def test_stub_without_a_raw_directory_saves_nothing_raw(tmp_path):
    with StubModel(str(tmp_path / 'requests.jsonl')) as stub:
        with pytest.raises(ValueError):
            stub.raw(0)
    assert sorted(p.name for p in tmp_path.iterdir()) == []


@pytest.mark.parametrize('harness', sorted(record.HARNESSES))
def test_every_harness_has_a_setup(harness):
    binary, setup = record.HARNESSES[harness]
    assert binary and callable(setup)


def test_mangled_paths_match_claude_codes_project_directory_names():
    assert record.mangled('/tmp/dataset-world-a9_yuyac/work') == '-tmp-dataset-world-a9-yuyac-work'


def test_per_run_ids_are_normalised():
    body = {'metadata': {'user_id': '{"device_id":"abc","session_id":"xyz"}'}, 'messages': []}
    out = record.normalise_ids(body)
    assert out['metadata']['user_id'] == record.ZERO_USER_ID and body['metadata']['user_id'].startswith('{"device')
    assert record.normalise_ids({'messages': []}) == {'messages': []}


def test_hermes_setup_points_at_the_stub_and_runs_both_hooks_on_pre_llm_call(tmp_path):
    (tmp_path / 'w').mkdir()
    env = record.build_world(tmp_path / 'w', REPO / 'data' / 'us' / 'ghcn.sqlite', declaration='described', instruction='off')
    command, env = record.setup_hermes(tmp_path / 'w', 'http://127.0.0.1:9', env)
    config = (Path(env['HOME']) / '.hermes' / 'config.yaml').read_text()
    assert 'base_url: http://127.0.0.1:9/v1' in config and 'hooks_auto_accept: true' in config
    hooks = [line.split('hook.sh ')[1] for line in config.splitlines() if 'hook.sh' in line]
    assert hooks == ['session-start', 'prompt'] and env['HERMES_ACCEPT_HOOKS'] == '1'
    assert command('q', '-t', 'x') == ['hermes', '-t', 'x', '-z', 'q']


def test_hermes_hook_script_expands_a_notation(tmp_path):
    hook = REPO / 'dataset' / 'skill' / 'harnesses' / 'hermes' / 'hook.sh'
    stdin = json.dumps({'hook_event_name': 'pre_llm_call',
                        'extra': {'user_message': 'How many rows in `ds:stations`?', 'is_first_turn': True}})
    env = {'PATH': os.environ['PATH'], 'DATASET_SKILL_HOME': str(REPO / 'dataset' / 'skill'),
           'DATASET_SKILL_DB': str(REPO / 'data' / 'us' / 'ghcn.sqlite')}
    out = subprocess.run([str(hook), 'prompt'], input=stdin, capture_output=True, text=True, env=env, check=True)
    assert 'ref="ds:stations"' in json.loads(out.stdout)['context']



def test_main_request_finds_a_prompt_with_a_backslash():
    prompt = r'In `\ds:stations:first`, which character?'
    requests = [{'path': '/v1/chat/completions', 'body': {'messages': [{'role': 'user', 'content': prompt}]}}]
    assert record.main_request(requests, prompt) is requests[0]
