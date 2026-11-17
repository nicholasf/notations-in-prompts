"""What the server's tool resolves a notation to."""

import pytest

from sqlite_mcp.resolve import resolve


def test_a_table_resolves_to_its_description(db):
    result = resolve('ds:sales', db)
    assert result.ok and result.text.startswith('Table sales: 7 rows.')


def test_first_with_a_count(db):
    result = resolve('ds:sales:first:3', db)
    assert result.ok and result.text.splitlines()[0] == 'First 3 rows of table sales (of 7):'


def test_a_query_runs_read_only(db):
    assert resolve('ds:sql`SELECT COUNT(*) AS n FROM sales`', db).text.splitlines()[-1] == '7'
    assert not resolve('ds:sql`DELETE FROM sales`', db).ok


@pytest.mark.parametrize('notation, words', [
    ('ds:sale', ['ds:sale could not be resolved.', "Unknown table 'sale'", 'Did you mean: ds:sales']),
    ('ds:sales:first:50', ['must be from 1 to 20', 'Did you mean: ds:sales:first:20?']),
    ('\\ds:sales', ['escaped with a backslash']),
])
def test_failures_say_why_and_suggest_notations(db, notation, words):
    result = resolve(notation, db)
    assert not result.ok
    for word in words:
        assert word in result.text


def test_no_database(tmp_path):
    assert 'SQLITE_MCP_DB' in resolve('ds:sales', None).text
    assert 'could not be opened' in resolve('ds:sales', tmp_path / 'absent.sqlite').text
