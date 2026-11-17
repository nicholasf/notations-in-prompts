from sqlite_rag.chunks import chunk_database, comments


def test_one_chunk_per_table_then_one_per_row_in_table_order(db):
    chunks = chunk_database(db)
    assert [c.id for c in chunks] == ['table:sales'] + [f'row:sales:{n}' for n in range(1, 6)] + [
        'table:shops', 'row:shops:1', 'row:shops:2']
    assert all(c.kind == ('table' if c.id.startswith('table:') else 'row') for c in chunks)


def test_a_table_chunk_has_its_count_columns_comments_and_keys(db):
    sales = chunk_database(db)[0]
    assert sales.text.startswith('Table sales (5 rows). Columns: id (INTEGER, primary key); ')
    assert 'amount (INTEGER, NOT NULL): in cents' in sales.text
    assert 'Foreign keys: shop references shops(code).' in sales.text


def test_rows_and_nulls(db):
    rows = {c.id: c.text for c in chunk_database(db)}
    assert rows['row:sales:1'] == 'sales row 1: id 1, shop AAA, amount 300, note null'
    assert rows['row:sales:3'] == 'sales row 3: id 3, shop AAA, amount 900, note refund'


def test_views_are_left_out(db):
    assert not any(c.table == 'big_sales' for c in chunk_database(db))


def test_comments_are_read_from_the_create_table():
    assert comments('CREATE TABLE t (\n  a TEXT, -- the a\n  b INT\n)') == {'a': 'the a'}
