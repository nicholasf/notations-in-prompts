"""Tests for the recorder's pure parts and the personal-details scanner. No harness is run.

Fake secrets and addresses are built from pieces so that scanning the repository stays clean.
"""

import json
import os
import urllib.request

import pytest

from harness import record, scan_personal
from harness.stub_model import REPLY, StubModel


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
        {'role': 'system', 'content': '[dataset] ds:<table> hint\n<skill-notation skill="dataset">...'},
    ],
}


def test_locate_distinguishes_the_system_prompt_from_later_system_messages():
    assert record.locate(BODY, '<skill-notation skill="dataset">') == ['messages[1]:system']
    assert record.locate(BODY, 'You are a harness') == ['system']
    leading = {'messages': [{'role': 'system', 'content': 'x [dataset] ds:<table>'}, {'role': 'user', 'content': 'q'}]}
    assert record.locate(leading, '[dataset] ds:<table>') == ['system']


def test_check():
    assert record.check(BODY, hint=True, expect_blocks=True) == []
    assert record.check(BODY, hint=False, expect_blocks=True) == ['hint present although switched off']
    in_system = {'system': '<skill-notation skill="dataset">', 'messages': [{'role': 'user', 'content': 'q'}]}
    assert 'expanded forms landed in the system prompt' in record.check(in_system, False, True)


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
