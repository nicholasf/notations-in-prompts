import sqlite3

import pytest

from dataset_skill.backend import NotFound
from dataset_skill.sqlite_backend import SQLiteBackend, column_comments


def test_handles_cover_tables_and_views_but_not_unaddressable_names(backend):
    handles = backend.list_handles()
    for name in ('sales', 'shops', 'big_sales'):
        assert {name, f'{name}:schema', f'{name}:sample'} <= set(handles)
    assert not any('odd' in h for h in handles)


def test_describe_table(backend):
    assert backend.expand('sales') == (
        'Table sales: 7 rows.\n'
        'Columns: id, shop, amount, note.\n'
        'Foreign keys: shop references shops(code).')


def test_describe_view(backend):
    assert backend.expand('big_sales') == 'View big_sales: 4 rows.\nColumns: id, amount.'


def test_table_names_match_case_insensitively(backend):
    assert backend.expand('SALES').startswith('Table sales: 7 rows.')


def test_schema_shows_types_nullability_references_and_comments(backend):
    assert backend.expand('sales:schema') == (
        'Schema of table sales:\n'
        '- id INTEGER, nullable\n'
        '- shop TEXT, NOT NULL, references shops(code)\n'
        '- amount INTEGER, NOT NULL: in cents\n'
        '- note TEXT, nullable\n'
        'Primary key: id.')
    assert '- code TEXT, nullable: three-letter shop code' in backend.expand('shops:schema')


def test_sample_shows_first_rows_with_nulls(backend):
    lines = backend.expand('sales:sample').splitlines()
    assert lines[0] == 'First 5 rows of table sales (of 7):'
    assert lines[1] == 'id | shop | amount | note'
    assert lines[2] == '1 | AAA | 300 | NULL'
    assert lines[4] == '3 | AAA | 900 | refund'
    assert len(lines) == 7


def test_sample_of_a_view(backend):
    assert backend.expand('big_sales:sample').splitlines()[0] == 'First 4 rows of view big_sales (of 4):'


def test_unknown_table_suggests(backend):
    with pytest.raises(NotFound) as e:
        backend.expand('sale')
    assert e.value.message == "Unknown table 'sale' in the dataset."
    assert e.value.suggestions[0] == 'sales'


def test_unknown_table_with_aspect_suggests_the_full_handle(backend):
    with pytest.raises(NotFound) as e:
        backend.expand('sale:schema')
    assert 'sales:schema' in e.value.suggestions


def test_unknown_aspect_suggests(backend):
    with pytest.raises(NotFound) as e:
        backend.expand('sales:shema')
    assert e.value.suggestions[0] == 'sales:schema'
    assert 'use schema or sample' in e.value.message


def test_too_many_parts(backend):
    with pytest.raises(NotFound) as e:
        backend.expand('sales:schema:extra')
    assert "Unknown handle 'sales:schema:extra'" in e.value.message
    assert 'sales:schema' in e.value.suggestions


def test_nothing_close_gives_no_suggestions(backend):
    with pytest.raises(NotFound) as e:
        backend.expand('zzzzzz')
    assert e.value.text() == "Unknown table 'zzzzzz' in the dataset."


def test_missing_database(tmp_path):
    with pytest.raises(FileNotFoundError):
        SQLiteBackend(tmp_path / 'absent.sqlite')


def test_database_is_opened_read_only(backend):
    with pytest.raises(sqlite3.OperationalError):
        backend.con.execute('DELETE FROM sales')


def test_column_comments_handles_quotes_and_first_line():
    sql = 'CREATE TABLE t ("a b" INT, -- not a column name match\n  [c] TEXT, -- see c\n  `d` REAL -- see d\n)'
    assert column_comments(sql, ['a b', 'c', 'd']) == {'c': 'see c', 'd': 'see d'}
    assert column_comments('CREATE TABLE t (x INT -- first line)', ['x']) == {'x': 'first line)'}


def test_a_file_that_is_not_a_database_is_rejected_on_open(tmp_path):
    junk = tmp_path / 'junk.sqlite'
    junk.write_text('not a database')
    with pytest.raises(sqlite3.DatabaseError):
        SQLiteBackend(junk)
