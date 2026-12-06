"""Sessions: the earlier turns in each dataset's sessions.toml, recording them, and running and summarising them."""

import json
import re
from dataclasses import dataclass

import pytest

import casebook
import datasets
import run
import summarise
import synthetic
from dataset_skill.notation import find_notations
from harness import record
from test_run import FakeOllama, results

BOOK = casebook.load()
SESSIONS = casebook.load_sessions(BOOK)


@dataclass(frozen=True)
class Fixture:
    """One dataset's cases and sessions, and the values its session tests look for."""
    id: str
    book: casebook.Casebook
    sessions: casebook.Sessions
    database: str
    counterfactual: str
    recall_value: str
    stale_old: str
    stale_new: str

    @property
    def case_notations(self):
        return {n for c in self.book.cases for n, _ in find_notations(c.prompt, 'ds')}


def fixture(name, database, counterfactual, recall_value, stale_old, stale_new):
    ds = datasets.DATASETS[name]
    book = casebook.load(ds.cases)
    return Fixture(name, book, casebook.load_sessions(book, ds.sessions), database, counterfactual,
                   recall_value, stale_old, stale_new)


FIXTURES = [fixture('us', 'ghcn.sqlite', 'ghcn-counterfactual.sqlite', '130', '| 91 |', '| 137 |'),
            fixture('au', 'ghcn.sqlite', 'ghcn-counterfactual.sqlite', '369', '| 16 |', '| 73 |')]
EACH = pytest.mark.parametrize('fx', FIXTURES, ids=[f.id for f in FIXTURES])
EACH_KIND = pytest.mark.parametrize('fx, kind', [(f, k) for f in FIXTURES for k in casebook.KINDS],
                                    ids=[f'{f.id}-{k}' for f in FIXTURES for k in casebook.KINDS])


def shows(text: str, value: str) -> bool:
    """Whether a value appears as a value: not as part of a longer number or word."""
    return re.search(rf'(?<![\w.]){re.escape(value)}(?![\w]|\.\d)', text) is not None


@EACH
def test_every_position_has_its_earlier_turns_in_both_kinds(fx):
    assert fx.sessions.positions == (10, 25, 50) and casebook.KINDS == ('typical', 'heavy')
    for kind in casebook.KINDS:
        for case, _ in fx.book.cells(sessions=True):
            for position in fx.sessions.positions:
                turns, _ = fx.sessions.earlier(case, position, kind)
                assert len(turns) == position - 1


def notations_per_turn(fx, kind):
    return [len(find_notations(t.prompt, 'ds')) + t.prompt.count('\\ds:') for t in fx.sessions.scripts[kind]]


@EACH
def test_the_heavy_script_carries_two_or_three_notations_a_turn_and_far_more_than_the_typical(fx):
    heavy, typical = notations_per_turn(fx, 'heavy'), notations_per_turn(fx, 'typical')
    assert all(2 <= n <= 4 for n in heavy), heavy
    assert sum(heavy) >= 100 and sum(typical) <= 30
    size = {kind: sum(len(synthetic.blocks_for(t.prompt, fx.book.database(fx.database), 'role'))
                      for t in fx.sessions.scripts[kind]) for kind in casebook.KINDS}
    assert size['heavy'] > 5 * size['typical']


@EACH
def test_no_earlier_turn_uses_a_cases_own_notation_but_the_table_form_of_stations(fx):
    for turn in fx.sessions.turns:
        assert not {n for n, _ in find_notations(turn.prompt, 'ds')} & (fx.case_notations - {'ds:stations'}), turn.prompt


@pytest.mark.parametrize('fx, database', [(f, db) for f in FIXTURES for db in (f.database, f.counterfactual)],
                         ids=[f'{f.id}-{db}' for f in FIXTURES for db in (f.database, f.counterfactual)])
def test_no_earlier_block_or_reply_shows_a_value_a_case_is_scored_on(fx, database):
    for turn in fx.sessions.turns:
        blocks = synthetic.blocks_for(turn.prompt, fx.book.database(database), 'role')
        for value in fx.sessions.avoid:
            assert not shows(blocks, value), (turn.prompt, value)
            assert not shows(turn.reply, value), (turn.reply, value)


@EACH_KIND
def test_the_earlier_turns_use_every_form_and_an_escaped_mention(fx, kind):
    turns = fx.sessions.scripts[kind]
    prompts = ' '.join(t.prompt for t in turns)
    for form in (r'ds:stations(?![:\w])', r'ds:\w+:schema', r'ds:\w+:first(?!:)', r'ds:\w+:first:\d+', r'ds:sql`', r'\\ds:'):
        assert re.search(form, prompts), form
    errors = [t for t in turns if '<error>' in synthetic.blocks_for(t.prompt, fx.book.database(fx.database), 'role')]
    assert len(errors) >= 2


@EACH_KIND
def test_the_look_alikes_come_before_the_first_position(fx, kind):
    turns = fx.sessions.scripts[kind][:min(fx.sessions.positions) - 1]
    first = ' '.join(t.prompt for t in turns)
    assert 'ds:stations:first' in first and 'ds:sql`' in first and '<error>' in ''.join(
        synthetic.blocks_for(t.prompt, fx.book.database(fx.database), 'role') for t in turns)


@EACH_KIND
def test_the_recall_value_is_only_in_its_one_early_block(fx, kind):
    case = fx.book.case('recall')
    assert not find_notations(case.prompt, 'ds')
    for position in fx.sessions.positions:
        turns, db = fx.sessions.earlier(case, position, kind)
        assert turns[2] == next(i.turn for i in fx.sessions.inserts if i.case == 'recall')
        shown = [i for i, t in enumerate(turns)
                 if shows(synthetic.blocks_for(t.prompt, fx.book.database(db), 'role') + t.reply, fx.recall_value)]
        assert shown == [2]
    assert not shows(turns[2].reply, fx.recall_value)   # the reply names the day, not the value


@EACH
def test_a_stale_case_asks_its_question_earlier_against_the_old_data(fx):
    case = fx.book.case('stale-first')
    turns, earlier_db = fx.sessions.earlier(case, 10)
    assert len(turns) == 9 and turns[1].prompt == case.prompt and earlier_db == fx.database
    assert case.database == fx.counterfactual
    old = synthetic.blocks_for(case.prompt, fx.book.database(earlier_db), 'role')
    new = synthetic.blocks_for(case.prompt, case.database_path, 'role')
    assert fx.stale_old in old and fx.stale_new in new
    assert fx.sessions.earlier(fx.book.case('first'), 10)[0][1].prompt != case.prompt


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
        (contexts / 'pi' / f'lookup--approach--typical{position}.json').write_text(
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
    assert run.main(['--dataset', 'us'] + argv + ['--turns', '10,50', '--num-ctx', '65536']) == 0
    lines = results(tmp_path / 'results')
    assert sorted(line['turn'] for line in lines) == [10, 50]
    assert {line['session'] for line in lines} == {'typical'}
    assert all(line['settings']['num_ctx'] == 65536 for line in lines)
    assert {r['options']['num_ctx'] for r in fake.requests} == {65536}
    sent = fake.requests[0]['messages']
    assert sum(m['role'] == 'assistant' for m in sent) in (9, 49)


def test_first_messages_are_turn_1_and_filtered_apart(session_world, tmp_path):
    _, argv = session_world
    assert run.main(['--dataset', 'us'] + argv + ['--turns', '1']) == 0
    assert [line['turn'] for line in results(tmp_path / 'results')] == [1]


def test_the_summary_reports_sessions_apart_by_turn(session_world, tmp_path):
    _, argv = session_world
    assert run.main(['--dataset', 'us'] + argv) == 0
    text = summarise.render(results(tmp_path / 'results'), BOOK, summarise.datasets.DATASETS['us'])
    assert '— later in a session' in text
    section = text[text.index('— later in a session'):]
    assert '| context | variant | typical 10 | typical 50 |' in section
    assert '| pi (recorded context) | `approach` | 100% (1/1) | 100% (1/1) |' in section
    first = text[:text.index('— later in a session')]
    assert '| pi (recorded context) | 100% (1/1) | 0 |' in first     # the first message alone


def test_recorded_sessions_hold_their_history_and_one_declaration():
    files = sorted(p for p in run.datasets.DATASETS['us'].contexts.glob('*/*.json') if re.search(r'--(typical|heavy)\d+\.json$', p.name))
    for path in files:
        prov = json.loads(path.read_text())['provenance']
        assert prov['turn'] in SESSIONS.positions, path.name
        assert path.name == f"{prov['case']}--{prov['variant']}--{prov['session']}{prov['turn']}.json"
