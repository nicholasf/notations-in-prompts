"""Tool-call attempts: they always fail, and their motive is classified."""

import json
import sys
from pathlib import Path

import pytest

EVAL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EVAL))

import casebook  # noqa: E402
import rescore  # noqa: E402
import summarise  # noqa: E402
import toolcalls  # noqa: E402
from score import TOOL_CALL_FAILURE, score  # noqa: E402

BOOK = casebook.load()
LOOKUP = BOOK.case('lookup')
CALL = '<tool_call>\n<function=bash>\n<parameter=command>\nls /tmp/world/work\n</parameter>\n</function>\n</tool_call>'


def test_a_tool_call_attempt_fails_even_when_its_text_passes_the_checks():
    answer = 'The table has 112 rows. Let me verify.\n' + CALL
    assert score(LOOKUP, answer).passed
    result = score(LOOKUP, answer, tool_call=True)
    assert not result.passed and result.failed[0] == TOOL_CALL_FAILURE


@pytest.mark.parametrize('answer, calls, expected', [
    ('112 rows.', [], False),
    (CALL, [], True),
    ('{"name": "bash", "arguments": {"command": "ls"}}', [], True),
    ('', [{'function': {'name': 'bash', 'arguments': {}}}], True),
    ('<notation source="dataset" ref="ds:observations">\n</notation>', [], True),
    ('<skill-notation skill="dataset">\n  <notation>ds:observations</notation>\n</skill-notation>', [], True),
])
def test_attempt_detection(answer, calls, expected):
    assert toolcalls.attempted(answer, calls) is expected


def test_tools_named():
    calls = [{'function': {'name': 'Skill'}}]
    assert toolcalls.tools_named(CALL + '\n<function=ToolSearch>', calls) == ['Skill', 'bash', 'ToolSearch']
    assert toolcalls.tools_named('no call', []) == []


@pytest.mark.parametrize('answer, thinking, calls, expected', [
    ('<skill-notation skill="dataset"><notation>ds:observations</notation></skill-notation>', '', [],
     'imitated the hook'),
    (CALL, 'Let me use ToolSearch to find the dataset tool.', [], 'calling the notation as a tool'),
    ('', 'thinking', [{'function': {'name': 'Skill'}}], 'calling the notation as a tool'),
    (CALL, 'The sample only shows the first 5 rows. I need to find the actual data file.', [],
     'looking for the data itself'),
    (CALL, 'It states 112 rows. Just to be safe, let me quickly check.', [], 'verifying the expanded form'),
    (CALL, 'Hmm.', [], 'other'),
])
def test_motives(answer, thinking, calls, expected):
    assert toolcalls.motive(answer, thinking, calls) == expected


def test_only_the_end_of_the_reasoning_decides_the_motive():
    early = 'I could use ToolSearch here. ' + 'x ' * toolcalls.DECISION_CHARS
    assert toolcalls.motive(CALL, early + 'I need to find the actual data file.') == 'looking for the data itself'


def test_answer_in_reasoning_uses_the_positive_checks():
    assert toolcalls.answer_in_reasoning(LOOKUP, 'The block says 112 rows, but let me check.')
    assert not toolcalls.answer_in_reasoning(LOOKUP, 'Let me look around first.')
    assert not toolcalls.answer_in_reasoning(LOOKUP, '')


def test_rescore_marks_and_fails_tool_call_attempts():
    stored = {'case': 'lookup', 'error': None, 'answer': '112 rows. ' + CALL, 'tool_calls': [],
              'passed': True, 'failed_checks': []}
    new = rescore.rescore_line(stored, {'lookup': LOOKUP})
    assert new['attempted_tool_call'] is True and new['passed'] is False
    assert new['failed_checks'] == [TOOL_CALL_FAILURE]


def test_summary_reports_tool_call_attempts_by_motive_and_situation(contexts):
    base = {'run_id': 'r', 'runner': 'local', 'model': {'name': 'm', 'digest': 'd' * 64}, 'tools': False,
            'error': None, 'sample': 0, 'duration_s': 1.0, 'output_tokens': 1, 'variant': 'approach'}
    file = str(contexts / 'pi' / 'lookup--approach.json')
    ctx = {'level': 'pi', 'file': file, 'body_sha256': summarise.current_hash(file)}
    results = [
        {**base, 'case': 'lookup', 'context': ctx, 'answer': '112 rows.', 'passed': True, 'attempted_tool_call': False},
        {**base, 'case': 'lookup', 'context': ctx, 'answer': CALL, 'passed': False, 'attempted_tool_call': True,
         'thinking': 'It says 112 rows, but the actual data file may differ.', 'tool_calls': []},
    ]
    text = summarise.render(results, BOOK, summarise.datasets.DATASETS['us'])
    assert '### Tool-call attempts' in text
    assert '| pi (recorded context) |' in text and '50% (1/2)' in text
    assert '| looking for the data itself | 1 | 0 |' in text
    assert '| of which the answer was already in its reasoning | 1 | 0 |' in text
    assert json.dumps(text)   # renders to plain text
