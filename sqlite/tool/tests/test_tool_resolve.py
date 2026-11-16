"""What a call to the tool returns, and the CLI the harness runs."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from sqlite_tool.definition import NAME, definition
from sqlite_tool.resolve import resolve

SRC = Path(__file__).resolve().parents[1] / 'src'


def test_a_table_resolves_to_its_description(db):
    result = resolve('ds:sales', db)
    assert result.ok and result.text.startswith('Table sales: 7 rows.')


def test_first_with_a_count(db):
    result = resolve('ds:sales:first:3', db)
    assert result.ok and result.text.splitlines()[0] == 'First 3 rows of table sales (of 7):'
    assert len(result.text.splitlines()) == 2 + 3


def test_a_query_runs_read_only(db):
    assert resolve('ds:sql`SELECT COUNT(*) AS n FROM sales`', db).text.splitlines()[-1] == '7'
    refused = resolve('ds:sql`DELETE FROM sales`', db)
    assert not refused.ok and 'SELECT' in refused.text


def test_a_table_whose_name_starts_with_sql_is_a_table(db):
    assert resolve('ds:sqlish', db).text.startswith('Table sqlish: 1 rows.')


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
    assert 'SQLITE_TOOL_DB' in resolve('ds:sales', None).text
    assert 'could not be opened' in resolve('ds:sales', tmp_path / 'absent.sqlite').text
    junk = tmp_path / 'junk.sqlite'
    junk.write_text('not a database')
    assert 'could not be opened' in resolve('ds:sales', junk).text


def test_the_definition_lists_every_form_and_when_to_call():
    d = definition()
    assert d['name'] == NAME == 'sqlite_resolve'
    for form in ('ds:{table}', 'ds:{table}:schema', 'ds:{table}:first', 'ds:{table}:first:{n}', 'ds:sql`{select}`'):
        assert f'- {form}:' in d['description']
    assert 'escaped with a backslash' in d['description']
    assert d['parameters']['required'] == ['notation']


def cli(*args, db=None):
    env = {**os.environ, 'PYTHONPATH': str(SRC)}
    env.pop('SQLITE_TOOL_DB', None)
    if db:
        env['SQLITE_TOOL_DB'] = str(db)
    return subprocess.run([sys.executable, '-m', 'sqlite_tool', *args], capture_output=True, text=True, env=env)


def test_cli(db):
    ok = cli('resolve', 'ds:sales', db=db)
    assert ok.returncode == 0 and ok.stdout.startswith('Table sales')
    bad = cli('resolve', 'ds:sale', db=db)
    assert bad.returncode == 1 and 'could not be resolved' in bad.stdout
    assert json.loads(cli('definition').stdout) == definition()
    assert cli().returncode == 2
