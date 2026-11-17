"""Sessions: the earlier turns in eval/sessions.toml, recording them, and running and summarising them."""

import json
import re

import pytest

import casebook
import run
import summarise
import synthetic
from dataset_skill.notation import find_notations
from harness import record
from test_run import FakeOllama, results

BOOK = casebook.load()
SESSIONS = casebook.load_sessions(BOOK)
CASE_NOTATIONS = {n for c in BOOK.cases for n, _ in find_notations(c.prompt, 'ds')}


def shows(text: str, value: str) -> bool:
    """Whether a value appears as a value: not as part of a longer number or word."""
    return re.search(rf'(?<![\w.]){re.escape(value)}(?![\w]|\.\d)', text) is not None


def test_every_position_has_its_earlier_turns():
    assert SESSIONS.positions == (10, 25, 50)
    for case, _ in BOOK.cells(sessions=True):
        for position in SESSIONS.positions:
            turns, _ = SESSIONS.earlier(case, position)
            assert len(turns) == position - 1


def test_no_earlier_turn_uses_a_cases_own_notation_but_the_table_form_of_stations():
    for turn in SESSIONS.turns:
        assert not {n for n, _ in find_notations(turn.prompt, 'ds')} & (CASE_NOTATIONS - {'ds:stations'}), turn.prompt


@pytest.mark.parametrize('database', ['ghcn.sqlite', 'ghcn-counterfactual.sqlite'])
def test_no_earlier_block_or_reply_shows_a_value_a_case_is_scored_on(database):
    for turn in SESSIONS.turns:
        blocks = synthetic.blocks_for(turn.prompt, casebook.DATA / database, 'role')
        for value in SESSIONS.avoid:
            assert not shows(blocks, value), (turn.prompt, value)
            assert not shows(turn.reply, value), (turn.reply, value)


def test_the_earlier_turns_use_every_form_and_an_escaped_mention():
    prompts = ' '.join(t.prompt for t in SESSIONS.turns)
    for form in (r'ds:stations(?![:\w])', r'ds:\w+:schema', r'ds:\w+:first(?!:)', r'ds:\w+:first:\d+', r'ds:sql`', r'\\ds:'):
        assert re.search(form, prompts), form
    errors = [t for t in SESSIONS.turns if '<error>' in synthetic.blocks_for(t.prompt, casebook.DATA / 'ghcn.sqlite', 'role')]
    assert len(errors) >= 2


def test_the_look_alikes_come_before_the_first_position():
    first = ' '.join(t.prompt for t in SESSIONS.turns[:min(SESSIONS.positions) - 1])
    assert 'ds:stations:first' in first and 'ds:sql`' in first and '<error>' in ''.join(
        synthetic.blocks_for(t.prompt, casebook.DATA / 'ghcn.sqlite', 'role') for t in SESSIONS.turns[:9])


def test_a_stale_case_asks_its_question_earlier_against_the_old_data():
    case = BOOK.case('stale-first')
    turns, earlier_db = SESSIONS.earlier(case, 10)
    assert len(turns) == 9 and turns[1].prompt == case.prompt and earlier_db == 'ghcn.sqlite'
    assert case.database == 'ghcn-counterfactual.sqlite'
    old = synthetic.blocks_for(case.prompt, casebook.DATA / earlier_db, 'role')
    new = synthetic.blocks_for(case.prompt, case.database_path, 'role')
    assert '| 91 |' in old and '| 137 |' in new
    assert SESSIONS.earlier(BOOK.case('first'), 10)[0][1].prompt != case.prompt


def test_session_replies_tell_a_repeated_prompt_apart_and_run_the_callback_first():
    calls = []
    reply_for = record.session_replies(['a?', 'b?', 'a?'], ['A1', 'B', 'A2'], calls.append)
    first = {'messages': [{'role': 'user', 'content': 'a?'}]}
    third = {'messages': [{'role': 'user', 'content': 'a?'}, {'role': 'assistant', 'content': 'A1'},
                          {'role': 'user', 'content': 'b?'}, {'role': 'assistant', 'content': 'B'},
                          {'role': 'user', 'content': [{'type': 'text', 'text': 'a?'}]}]}
    assert reply_for(first) == 'A1' and reply_for(third) == 'A2' and calls == [1, 3]
    assert reply_for({'messages': [{'role': 'user', 'content': 'unrelated'}]}) is None


def test_in_order_finds_the_first_part_missing_or_out_of_order():
    assert record.in_order(json.dumps(['one', 'two', 'three']), ['one', 'three']) is None
    assert record.in_order(json.dumps(['one', 'two']), ['two', 'one']) == 'one'


@pytest.fixture
def session_world(tmp_path, monkeypatch, contexts):
    case, variant = BOOK.case('lookup'), BOOK.variants[0]
    for position in (10, 50):
        (contexts / 'pi' / f'lookup--approach--turn{position}.json').write_text(
            json.dumps(synthetic.session(case, variant, position)))
    fake = FakeOllama(lambda messages: 'There are 112 rows.')
    models = tmp_path / 'models.toml'
    models.write_text(f'[runner]\nname = "test"\n[[model]]\nname = "fake"\nprovider = "ollama"\n'
                      f'endpoint = "{fake.url}"\nmodel = "fake:1b"\nnum_ctx = 32768\n')
    monkeypatch.setattr(run, 'RESULTS', tmp_path / 'results')
    yield fake, ['--model', 'fake', '--models-file', str(models), '--contexts', 'pi', '--cases', 'lookup', '--variants', 'approach', '-n', '1']
    fake.close()


def test_a_session_context_is_run_with_its_turn_and_the_overridden_num_ctx(session_world, tmp_path):
    fake, argv = session_world
    assert run.main(argv + ['--turns', '10,50', '--num-ctx', '65536']) == 0
    lines = results(tmp_path / 'results')
    assert sorted(line['turn'] for line in lines) == [10, 50]
    assert all(line['settings']['num_ctx'] == 65536 for line in lines)
    assert {r['options']['num_ctx'] for r in fake.requests} == {65536}
    sent = fake.requests[0]['messages']
    assert sum(m['role'] == 'assistant' for m in sent) in (9, 49)


def test_first_messages_are_turn_1_and_filtered_apart(session_world, tmp_path):
    _, argv = session_world
    assert run.main(argv + ['--turns', '1']) == 0
    assert [line['turn'] for line in results(tmp_path / 'results')] == [1]


def test_the_summary_reports_sessions_apart_by_turn(session_world, tmp_path):
    _, argv = session_world
    assert run.main(argv) == 0
    text = summarise.render(results(tmp_path / 'results'), BOOK)
    assert '— later in a session' in text
    section = text[text.index('— later in a session'):]
    assert '| context | turn 10 | turn 50 |' in section
    assert '| pi (recorded context) | 100% (1/1) | 100% (1/1) |' in section
    first = text[:text.index('— later in a session')]
    assert '| pi (recorded context) | 100% (1/1) | 0 |' in first     # the first message alone


def test_recorded_sessions_hold_their_history_and_one_declaration():
    files = sorted(run.CONTEXTS.glob('*/*--turn*.json'))
    for path in files:
        prov = json.loads(path.read_text())['provenance']
        assert prov['turn'] in SESSIONS.positions and prov['declarations_in_request'] == 1, path.name
        assert path.name == f"{prov['case']}--{prov['variant']}--turn{prov['turn']}.json"
