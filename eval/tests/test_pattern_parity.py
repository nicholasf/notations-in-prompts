"""The patterns give the model the same expanded form for the same notation.

Each pattern has its own resolver, by design: nothing is shared between them. So that a
comparison of the patterns measures how the expanded form reaches the model, and not what it
says, this checks every notation in the cases against the skill: the tool and the MCP server
return the same text when it resolves, and the same reason when it cannot (their own wording
around it).
"""

import pytest

import casebook
import datasets
from dataset_skill.notation import find_notations, resolve as skill_resolve
from dataset_skill.sqlite_backend import SQLiteBackend
from sqlite_mcp.resolve import resolve as mcp_resolve
from sqlite_tool.resolve import resolve as tool_resolve

BOOKS = {name: casebook.load(ds.cases) for name, ds in datasets.DATASETS.items()}
NOTATIONS = sorted({(name, case.database, notation) for name, book in BOOKS.items()
                    for case in book.cases for notation, _ in find_notations(case.prompt, 'ds')})


def test_the_cases_have_notations_to_compare():
    assert len(NOTATIONS) >= 10


@pytest.mark.parametrize('pattern', [tool_resolve, mcp_resolve], ids=['tool', 'mcp'])
@pytest.mark.parametrize('dataset, database, notation', NOTATIONS)
def test_the_patterns_match_the_skill(dataset, database, notation, pattern):
    path = BOOKS[dataset].database(database)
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
