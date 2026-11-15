import sqlite3

import pytest

from dataset_skill.backend import NotFound
from dataset_skill.sqlite_backend import SQLiteBackend, column_comments


def test_handles_cover_tables_and_views_but_not_unaddressable_names(backend):
    handles = backend.list_handles()
    for name in ('sales', 'shops', 'big_sales'):
        assert {name, f'{name}:schema', f'{name}:first'} <= set(handles)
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


def test_first_shows_the_first_five_rows_with_nulls(backend):
    lines = backend.expand('sales:first').splitlines()
    assert lines[0] == 'First 5 rows of table sales (of 7):'
    assert lines[1] == 'id | shop | amount | note'
    assert lines[2] == '1 | AAA | 300 | NULL'
    assert lines[4] == '3 | AAA | 900 | refund'
    assert len(lines) == 7


def test_first_of_a_view(backend):
    assert backend.expand('big_sales:first').splitlines()[0] == 'First 4 rows of view big_sales (of 4):'


@pytest.mark.parametrize('payload, first_line, rows', [
    ('sales:first:2', 'First 2 rows of table sales (of 7):', 2),
    ('sales:FIRST:7', 'First 7 rows of table sales (of 7):', 7),
    ('sales:first:20', 'First 7 rows of table sales (of 7):', 7),   # no more rows than the table has
    ('sales:first:1', 'First 1 rows of table sales (of 7):', 1),
])
def test_first_takes_a_count(backend, payload, first_line, rows):
    lines = backend.expand(payload).splitlines()
    assert lines[0] == first_line and len(lines) == rows + 2


@pytest.mark.parametrize('payload', ['sales:first:0', 'sales:first:21', 'sales:first:500'])
def test_a_count_out_of_range_is_an_error_with_the_largest_count_suggested(backend, payload):
    with pytest.raises(NotFound) as e:
        backend.expand(payload)
    assert e.value.message == f"The count in '{payload}' must be from 1 to 20."
    assert e.value.suggestions == ['sales:first:20']


@pytest.mark.parametrize('payload', ['sales:schema:3', 'sales:3', 'sales:first:3:4'])
def test_a_count_goes_only_after_first(backend, payload):
    with pytest.raises(NotFound, match='Unknown|Unknown handle'):
        backend.expand(payload)


def test_sample_is_not_a_form(backend):
    with pytest.raises(NotFound) as e:
        backend.expand('sales:sample')
    assert 'use schema, first or first:{n}' in e.value.message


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
    assert 'use schema, first or first:{n}' in e.value.message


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


# ── query (ds:sql) ───────────────────────────────────────────────────────────

def test_query_returns_the_query_header_and_rows(backend):
    assert backend.query("SELECT code, city FROM shops ORDER BY code") == (
        'Query: SELECT code, city FROM shops ORDER BY code\n'
        '2 rows:\n'
        'code | city\n'
        'AAA | Amberton\n'
        'BBB | Brayford')
    assert backend.query("SELECT city FROM shops WHERE code = 'AAA';").startswith(
        "Query: SELECT city FROM shops WHERE code = 'AAA'\n1 row:")


def test_query_allows_with_and_views(backend):
    assert '4 rows:' in backend.query('WITH b AS (SELECT * FROM big_sales) SELECT id FROM b')


def test_query_caps_rows_and_says_so(backend):
    from dataset_skill import sqlite_backend
    out = backend.query('WITH RECURSIVE c(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM c WHERE n < 50) SELECT n FROM c')
    lines = out.splitlines()
    assert 'returns more' in lines[1] and len(lines) == 3 + sqlite_backend.QUERY_ROWS


@pytest.mark.parametrize('sql', [
    'DELETE FROM sales',
    "UPDATE sales SET amount = 0",
    "INSERT INTO shops VALUES ('CCC', 'C')",
    'WITH x AS (SELECT 1) DELETE FROM sales',
    'DROP TABLE sales',
    "ATTACH 'other.db' AS other",
    'PRAGMA table_info(sales)',
    'SELECT 1; DELETE FROM sales',
    "SELECT load_extension('x')",
    '',
    'SELECT nope FROM sales',
])
def test_query_refuses_anything_but_a_working_select_and_changes_nothing(backend, db, sql):
    before = db.read_bytes()
    with pytest.raises(NotFound):
        backend.query(sql)
    assert db.read_bytes() == before
    assert backend.query('SELECT COUNT(*) FROM sales').endswith('\n7')   # still usable afterwards


def test_query_is_stopped_after_the_time_limit(backend, monkeypatch):
    from dataset_skill import sqlite_backend
    monkeypatch.setattr(sqlite_backend, 'QUERY_SECONDS', 0.2)
    with pytest.raises(NotFound, match='longer than'):
        backend.query('WITH RECURSIVE c(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM c) SELECT COUNT(*) FROM c')


def test_sql_is_reserved_and_never_a_table(tmp_path):
    path = tmp_path / 'r.sqlite'
    con = sqlite3.connect(path)
    con.execute('CREATE TABLE sql (x INTEGER)')
    con.commit()
    con.close()
    b = SQLiteBackend(path)
    assert b.list_handles() == []
    with pytest.raises(NotFound):
        b.expand('sql')
    b.close()
