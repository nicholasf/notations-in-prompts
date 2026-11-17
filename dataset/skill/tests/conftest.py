"""A synthetic database for the skill's tests. The skill's tests never read any other data."""

import sqlite3

import pytest

SCHEMA = """\
CREATE TABLE shops (
  code TEXT PRIMARY KEY,   -- three-letter shop code
  city TEXT NOT NULL
);
CREATE TABLE sales (
  id INTEGER PRIMARY KEY,
  shop TEXT NOT NULL REFERENCES shops(code),
  amount INTEGER NOT NULL, -- in cents
  note TEXT
);
CREATE VIEW big_sales AS SELECT id, amount FROM sales WHERE amount > 1000;
CREATE TABLE "odd name" (x INTEGER);
"""


@pytest.fixture
def db(tmp_path):
    path = tmp_path / 'synthetic.sqlite'
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    con.executemany('INSERT INTO shops VALUES (?, ?)', [('AAA', 'Amberton'), ('BBB', 'Brayford')])
    con.executemany('INSERT INTO sales VALUES (?, ?, ?, ?)',
                    [(i, 'AAA' if i % 2 else 'BBB', i * 300, None if i % 3 else 'refund') for i in range(1, 8)])
    con.commit()
    con.close()
    return path


@pytest.fixture
def backend(db):
    from dataset_skill.sqlite_backend import SQLiteBackend
    b = SQLiteBackend(db)
    yield b
    b.close()
