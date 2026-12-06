"""Follow-through: after a tool-call attempt, the harness's failure goes back and the model carries on."""

import json

import pytest

from harness import record
import run
import summarise
from test_run import FakeOllama, results

CALL = '<tool_call>\n<function=bash>\n<parameter=command>\nls\n</parameter>\n</function>\n</tool_call>'


def scripted(*replies):
    """A reply function that plays replies in order, keyed by how many assistant turns came before."""
    def reply(messages):
        turn = sum(m['role'] == 'assistant' for m in messages)
        return replies[min(turn, len(replies) - 1)]
    return reply


@pytest.fixture
def ollama(tmp_path, monkeypatch, contexts):
    fakes = []

    def make(*replies):
        fake = FakeOllama(scripted(*replies))
        fakes.append(fake)
        models = tmp_path / 'models.toml'
        models.write_text(f'[runner]\nname = "test"\n[[model]]\nname = "fake"\nprovider = "ollama"\n'
                          f'endpoint = "{fake.url}"\nmodel = "fake:1b"\nnum_ctx = 32768\n')
        return fake, ['--model', 'fake', '--models-file', str(models), '--cases', 'lookup',
                      '--variants', 'approach', '-n', '1']
    monkeypatch.setattr(run, 'RESULTS', tmp_path / 'results')
    yield make, tmp_path / 'results'
    for fake in fakes:
        fake.close()


def test_the_failure_goes_back_in_the_harness_words_and_the_model_recovers(ollama):
    make, root = ollama
    fake, argv = make(CALL, 'There are 112 rows.')
    assert run.main(['--dataset', 'us'] + argv + ['--contexts', 'pi', '--follow-through']) == 0
    [line] = results(root)
    steps = line['follow_through']['steps']
    assert [s['attempted_tool_call'] for s in steps] == [True, False]
    assert line['passed'] and line['answer'] == 'There are 112 rows.' and not line['attempted_tool_call']
    assert line['output_tokens'] == 20                       # both replies counted
    second = fake.requests[1]['messages']
    assert second[-2] == {'role': 'assistant', 'content': CALL}
    assert second[-1] == {'role': 'tool', 'content': 'Tool bash not found', 'tool_name': 'bash'}


def test_claude_code_words_a_disabled_built_in_tool_and_an_unknown_one_differently(ollama):
    make, _ = ollama
    fake, argv = make(CALL.replace('bash', 'Bash') + '\n<function=dataset>', 'There are 112 rows.')
    assert run.main(['--dataset', 'us'] + argv + ['--contexts', 'claude-code', '--follow-through']) == 0
    tool_results = [m for m in fake.requests[1]['messages'] if m['role'] == 'tool']
    assert [m['tool_name'] for m in tool_results] == ['Bash', 'dataset']
    assert 'Bash is disabled for this session' in tool_results[0]['content']
    assert tool_results[1]['content'] == '<tool_use_error>Error: No such tool available: dataset</tool_use_error>'


def test_a_model_that_keeps_calling_tools_stops_at_the_limit_and_fails(ollama):
    make, root = ollama
    _, argv = make(CALL)
    assert run.main(['--dataset', 'us'] + argv + ['--contexts', 'pi', '--follow-through']) == 0
    [line] = results(root)
    assert len(line['follow_through']['steps']) == run.MAX_STEPS
    assert line['attempted_tool_call'] and not line['passed']


def test_an_answer_without_a_tool_call_takes_one_step(ollama):
    make, root = ollama
    fake, argv = make('There are 112 rows.')
    assert run.main(['--dataset', 'us'] + argv + ['--contexts', 'pi', '--follow-through']) == 0
    [line] = results(root)
    assert len(line['follow_through']['steps']) == 1 and line['passed'] and len(fake.requests) == 1


def test_follow_through_samples_are_kept_apart_from_single_reply_samples(ollama):
    make, root = ollama
    fake, argv = make('There are 112 rows.')
    assert run.main(['--dataset', 'us'] + argv + ['--contexts', 'pi', '--follow-through']) == 0
    assert run.main(['--dataset', 'us'] + argv + ['--contexts', 'pi']) == 0        # not counted as done by the follow-through run
    assert len(fake.requests) == 2
    assert run.main(['--dataset', 'us'] + argv + ['--contexts', 'pi', '--follow-through']) == 0   # resumes: already done
    assert len(fake.requests) == 2


def test_a_level_without_recorded_tool_failures_is_refused(ollama, capsys, monkeypatch, tmp_path):
    make, _ = ollama
    _, argv = make('There are 112 rows.')
    monkeypatch.setattr(run, 'TOOL_FAILURES', tmp_path / 'none')
    assert run.main(['--dataset', 'us'] + argv + ['--contexts', 'pi', '--follow-through']) == 1
    assert '--tool-failures' in capsys.readouterr().err


def test_the_summary_reports_recovery_cost_and_persistence(ollama):
    make, root = ollama
    _, argv = make(CALL, 'There are 112 rows.')
    assert run.main(['--dataset', 'us'] + argv + ['--contexts', 'pi', '--follow-through']) == 0
    import casebook
    text = summarise.render(results(root), casebook.load(), summarise.datasets.DATASETS['us'])
    assert '— the skill with follow-through after tool calls' in text and '### After a failed tool call' in text
    assert '| pi (recorded context) | 100% (1/1) | 100% (1/1) | 100% (1/1) | 0 | 2.0 |' in text
    assert '| pi (recorded context) | 1 | 0 | 0 |' in text


@pytest.mark.parametrize('body, expected', [
    ({'messages': [{'role': 'user', 'content': 'q'}, {'role': 'tool', 'content': 'Tool bash not found'}]},
     'Tool bash not found'),
    ({'messages': [{'role': 'user', 'content': [{'type': 'tool_result', 'content': '<tool_use_error>x</tool_use_error>',
                                                 'is_error': True, 'tool_use_id': 't'}]}]},
     '<tool_use_error>x</tool_use_error>'),
    ({'messages': [{'role': 'user', 'content': 'no tool result'}]}, None),
])
def test_tool_result_text_reads_either_protocol(body, expected):
    assert record.tool_result_text(body) == expected


def test_recorded_tool_failures_name_the_tool_by_placeholder():
    for level in ('pi', 'claude-code', 'hermes'):
        data = run.load_tool_failures(level)
        assert set(data['templates']) == {'builtin', 'unknown'}
        assert all('{tool}' in t for t in data['templates'].values())
        assert data['provenance']['harness'] == level and data['builtin_tools']
        assert json.dumps(data)


def test_the_stub_plays_a_scripted_tool_call_then_text_in_both_protocols(tmp_path):
    import urllib.request
    from harness.stub_model import StubModel

    def post(url, path, body):
        request = urllib.request.Request(url + path, data=json.dumps(body).encode(),
                                         headers={'Content-Type': 'application/json'}, method='POST')
        with urllib.request.urlopen(request) as response:
            return json.load(response)

    script = [{'tool': 'Bash', 'input': {'command': 'ls'}}, 'done', {'tool': 'bash', 'input': {'command': 'ls'}}]
    with StubModel(str(tmp_path / 'r.jsonl'), script=script) as stub:
        first = post(stub.url, '/v1/messages', {'messages': [{'role': 'user', 'content': 'q'}]})
        second = post(stub.url, '/v1/messages', {'messages': [{'role': 'user', 'content': 'q'}]})
        third = post(stub.url, '/v1/chat/completions', {'messages': [{'role': 'user', 'content': 'q'}]})
    assert first['stop_reason'] == 'tool_use' and first['content'][0]['name'] == 'Bash'
    assert second['content'] == [{'type': 'text', 'text': 'done'}]
    call = third['choices'][0]['message']['tool_calls'][0]
    assert call['function'] == {'name': 'bash', 'arguments': '{"command": "ls"}'}


def test_a_recovered_tool_call_still_counts_as_a_tool_call_attempt(ollama):
    make, root = ollama
    _, argv = make(CALL, 'There are 112 rows.')
    assert run.main(['--dataset', 'us'] + argv + ['--contexts', 'pi', '--follow-through']) == 0
    import casebook
    text = summarise.render(results(root), casebook.load(), summarise.datasets.DATASETS['us'])
    section = text[text.index('### Tool-call attempts'):]
    assert '| pi (recorded context) | 100% (1/1) |' in section and 'No tool-call attempts.' not in section
    assert '`bash` 1' in section


def test_rates_near_0_and_100_keep_a_decimal():
    assert summarise.rate(319, 320) == '99.7% (319/320)' and summarise.rate(1, 320) == '0.3% (1/320)'
    assert summarise.rate(320, 320) == '100% (320/320)' and summarise.rate(1, 2) == '50% (1/2)'
