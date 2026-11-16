"""The patterns give the model the same expanded form for the same notation.

Each pattern has its own resolver, by design: nothing is shared between them. So that a
comparison of the patterns measures how the expanded form reaches the model, and not what it
says, this checks every notation in the cases against the skill: the tool and the MCP server
return the same text when it resolves, and the same reason when it cannot (their own wording
around it).
"""

import pytest

import casebook
from dataset_skill.notation import find_notations, resolve as skill_resolve
from dataset_skill.sqlite_backend import SQLiteBackend
from sqlite_mcp.resolve import resolve as mcp_resolve
from sqlite_tool.resolve import resolve as tool_resolve

BOOK = casebook.load()
NOTATIONS = sorted({(case.database, notation)
                    for case in BOOK.cases for notation, _ in find_notations(case.prompt, 'ds')})


def test_the_cases_have_notations_to_compare():
    assert len(NOTATIONS) >= 10


@pytest.mark.parametrize('pattern', [tool_resolve, mcp_resolve], ids=['tool', 'mcp'])
@pytest.mark.parametrize('database, notation', NOTATIONS)
def test_the_patterns_match_the_skill(database, notation, pattern):
    path = casebook.DATA / database
    backend = SQLiteBackend(path)
    try:
        payload = dict(find_notations(notation, 'ds'))[notation]
        tag, text = skill_resolve(payload, backend)
    finally:
        backend.close()
    result = pattern(notation, path)
    if tag == 'expanded':
        assert result.ok and result.text == text
    else:
        assert not result.ok and text.split(' Did you mean')[0] in result.text
