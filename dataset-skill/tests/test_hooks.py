import json
import subprocess
import sys
from pathlib import Path

import pytest

from dataset_skill.hooks import main, parse_argv, run

SRC = Path(__file__).resolve().parents[1] / 'src'


@pytest.fixture
def env(monkeypatch, db):
    monkeypatch.setenv('DATASET_SKILL_DB', str(db))
    monkeypatch.delenv('DATASET_SKILL_DECLARATION', raising=False)
    monkeypatch.delenv('DATASET_SKILL_INSTRUCTION', raising=False)
    return monkeypatch


def claude_input(prompt):
    return json.dumps({'hook_event_name': 'UserPromptSubmit', 'prompt': prompt, 'session_id': 'x'})



def hermes_input(prompt, first_turn=True):
    """What a Hermes Agent shell hook gets on stdin for pre_llm_call."""
    return json.dumps({'hook_event_name': 'pre_llm_call', 'tool_name': None, 'session_id': 'x',
                       'extra': {'user_message': prompt, 'is_first_turn': first_turn,
                                 'conversation_history': [{'role': 'user', 'content': prompt}]}})

# ── session-start ────────────────────────────────────────────────────────────

def test_session_start_prints_the_declaration_with_descriptions_by_default(env):
    out = run('session-start', 'text', '')
    assert out.startswith('<skill-notation-key skill="dataset" key="ds">')
    assert '<pattern>ds:{table}:first</pattern>' in out and '<description>the first 5 rows, in table order</description>' in out
    assert '<pattern>ds:{table}:first:{n}</pattern>' in out


def test_session_start_declaration_without_descriptions_or_off(env):
    env.setenv('DATASET_SKILL_DECLARATION', 'patterns')
    out = run('session-start', 'text', '')
    assert '<pattern>ds:{table}</pattern>' in out and '<description>' not in out
    env.setenv('DATASET_SKILL_DECLARATION', 'off')
    assert run('session-start', 'text', '') == ''
    assert run('session-start', 'claude', '') == ''


def test_an_unknown_setting_falls_back_to_the_default(env, capsys):
    env.setenv('DATASET_SKILL_DECLARATION', 'loud')
    assert '<description>' in run('session-start', 'text', '')
    assert 'DATASET_SKILL_DECLARATION' in capsys.readouterr().err


def test_session_start_claude_format(env):
    out = json.loads(run('session-start', 'claude', ''))
    assert out['hookSpecificOutput']['hookEventName'] == 'SessionStart'
    assert out['hookSpecificOutput']['additionalContext'].startswith('<skill-notation-key')


def test_session_start_needs_no_database(env):
    env.delenv('DATASET_SKILL_DB')
    assert run('session-start', 'text', '').startswith('<skill-notation-key')


# ── prompt ───────────────────────────────────────────────────────────────────

def test_prompt_text_format(env):
    out = run('prompt', 'text', 'How many rows are in `ds:sales`?')
    assert '<notation>ds:sales</notation>' in out and 'Table sales: 7 rows.' in out


def test_prompt_claude_format(env):
    out = json.loads(run('prompt', 'claude', claude_input('ds:sales:schema')))
    assert out['hookSpecificOutput']['hookEventName'] == 'UserPromptSubmit'
    assert 'Schema of table sales:' in out['hookSpecificOutput']['additionalContext']


def test_prompt_without_notations_prints_nothing(env):
    assert run('prompt', 'text', 'just a question') == ''
    assert run('prompt', 'claude', claude_input('just a question')) == ''


def test_instruction_is_off_by_default_and_can_be_switched_on(env):
    assert '<instruction>' not in run('prompt', 'text', 'ds:sales')
    env.setenv('DATASET_SKILL_INSTRUCTION', 'link')
    assert "refers to. Answer from it.</instruction>" in run('prompt', 'text', 'ds:sales')
    env.setenv('DATASET_SKILL_INSTRUCTION', 'role')
    assert 'There is nothing more to fetch.</instruction>' in run('prompt', 'text', 'ds:sales')


def test_unset_database_gives_an_error_block(env):
    env.delenv('DATASET_SKILL_DB')
    out = run('prompt', 'text', 'ds:sales')
    assert '<error>' in out and 'set DATASET_SKILL_DB' in out


def test_missing_database_gives_an_error_block(env, tmp_path):
    env.setenv('DATASET_SKILL_DB', str(tmp_path / 'absent.sqlite'))
    out = run('prompt', 'text', 'ds:sales and ds:shops')
    assert out.count('<error>') == 2 and 'could not be opened' in out


def test_unreadable_database_gives_an_error_block(env, tmp_path):
    junk = tmp_path / 'junk.sqlite'
    junk.write_text('not a database')
    env.setenv('DATASET_SKILL_DB', str(junk))
    out = run('prompt', 'text', 'ds:sales')
    assert '<error>' in out


# ── Entry point ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize('argv', [[], ['nope'], ['prompt', '--format'], ['prompt', '--format', 'xml'],
                                  ['prompt', 'extra']])
def test_bad_arguments(argv):
    with pytest.raises(ValueError):
        parse_argv(argv)


def test_bad_claude_json_fails_quietly(env, monkeypatch, capsys):
    monkeypatch.setattr(sys, 'stdin', __import__('io').StringIO('{not json'))
    assert main(['prompt', '--format', 'claude']) == 0
    captured = capsys.readouterr()
    assert captured.out == '' and 'dataset hook prompt' in captured.err


def test_module_entry_point(env, db):
    result = subprocess.run([sys.executable, '-m', 'dataset_skill', 'hook', 'prompt', '--format', 'claude'],
                            input=claude_input('ds:sales'), capture_output=True, text=True,
                            env={'PYTHONPATH': str(SRC), 'DATASET_SKILL_DB': str(db)})
    assert result.returncode == 0
    assert 'Table sales' in json.loads(result.stdout)['hookSpecificOutput']['additionalContext']


# ── hermes ───────────────────────────────────────────────────────────────────

def test_hermes_prompt_reads_the_user_message_and_writes_context(env):
    out = json.loads(run('prompt', 'hermes', hermes_input('How many rows are in `ds:sales`?')))
    assert list(out) == ['context'] and 'Table sales: 7 rows.' in out['context']
    assert run('prompt', 'hermes', hermes_input('just a question')) == ''


def test_hermes_session_start_prints_on_the_first_turn_only(env):
    assert json.loads(run('session-start', 'hermes', hermes_input('q')))['context'].startswith('<skill-notation-key')
    assert run('session-start', 'hermes', hermes_input('q', first_turn=False)) == ''
    env.setenv('DATASET_SKILL_DECLARATION', 'off')
    assert run('session-start', 'hermes', hermes_input('q')) == ''


def test_hermes_session_start_reads_stdin(env, monkeypatch, capsys):
    monkeypatch.setattr(sys, 'stdin', __import__('io').StringIO(hermes_input('q', first_turn=False)))
    assert main(['session-start', '--format', 'hermes']) == 0
    assert capsys.readouterr().out == ''
