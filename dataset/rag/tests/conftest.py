"""A synthetic database and a fake embedding server for the RAG pattern's tests. The tests never
read any other data and never call a real model."""

import hashlib
import json
import math
import re
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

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
"""
DIGEST = 'd' * 64
DIMENSIONS = 32


@pytest.fixture
def db(tmp_path):
    path = tmp_path / 'synthetic.sqlite'
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    con.executemany('INSERT INTO shops VALUES (?, ?)', [('AAA', 'Amberton'), ('BBB', 'Brayford')])
    con.executemany('INSERT INTO sales VALUES (?, ?, ?, ?)',
                    [(i, 'AAA' if i % 2 else 'BBB', i * 300, None if i % 3 else 'refund') for i in range(1, 6)])
    con.commit()
    con.close()
    return path


def bag_of_words(text: str) -> list[float]:
    """A stand-in for an embedding: each word, hashed, counts towards one dimension. Texts that
    share words point in similar directions, which is all the tests need."""
    vector = [0.0] * DIMENSIONS
    for word in re.findall(r'[a-z0-9]+', text.lower()):
        vector[int(hashlib.sha256(word.encode()).hexdigest(), 16) % DIMENSIONS] += 1.0
    norm = math.sqrt(sum(x * x for x in vector)) or 1.0
    return [x / norm for x in vector]


class FakeOllama:
    def __init__(self, digest=DIGEST):
        self.inputs = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def send(self, payload):
                data = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                self.send({'models': [{'name': 'nomic-embed-text:latest', 'digest': fake.digest}]})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers['Content-Length'])) or b'{}')
                if self.path == '/api/tags':
                    return self.do_GET()
                fake.inputs += body['input']
                self.send({'embeddings': [bag_of_words(t.split(': ', 1)[-1]) for t in body['input']]})

        self.digest = digest
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f'http://127.0.0.1:{self.server.server_address[1]}'


@pytest.fixture
def ollama():
    fake = FakeOllama()
    yield fake
    fake.server.shutdown()
    fake.server.server_close()
