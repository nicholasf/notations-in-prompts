import json

import pytest

from sqlite_rag.embed import EmbedError, PREFIXES
from sqlite_rag.index import IndexFileError, build, read, write
from sqlite_rag.retrieve import block, cosine, search, top


def test_cosine():
    assert cosine([1, 0], [2, 0]) == pytest.approx(1.0)
    assert cosine([1, 0], [0, 3]) == pytest.approx(0.0)
    assert cosine([0, 0], [1, 1]) == 0.0


def test_the_index_holds_every_chunk_with_a_rounded_vector(db, ollama, tmp_path):
    index = build(db, ollama.url)
    assert index['model'] == 'nomic-embed-text' and index['digest'] == 'd' * 64
    assert index['dimensions'] == 32 and index['database'] == 'synthetic.sqlite'
    assert len(index['chunks']) == 9
    assert all(len(str(x).split('.')[-1]) <= 6 for c in index['chunks'] for x in c['vector'])
    assert all(t.startswith(PREFIXES['document']) for t in ollama.inputs)
    path = tmp_path / 'index.json'
    write(index, path)
    assert read(path) == index
    assert len(path.read_text().splitlines()) == 6 + 9 + 2   # one line per chunk


def test_a_bad_index_is_refused(tmp_path):
    (tmp_path / 'x.json').write_text('{"chunks": []}')
    with pytest.raises(IndexFileError):
        read(tmp_path / 'x.json')
    with pytest.raises(IndexFileError):
        read(tmp_path / 'missing.json')


def test_search_ranks_by_similarity_with_the_query_prefix(db, ollama):
    index = build(db, ollama.url)
    ollama.inputs.clear()
    results = search(index, 'sales row 3 amount 900 note refund', ollama.url, k=3)
    assert ollama.inputs == [PREFIXES['query'] + 'sales row 3 amount 900 note refund']
    assert results[0][1]['id'] == 'row:sales:3' and len(results) == 3
    assert [s for s, _ in results] == sorted((s for s, _ in results), reverse=True)


def test_a_different_model_digest_is_refused(db, ollama):
    index = build(db, ollama.url)
    ollama.digest = 'e' * 64
    with pytest.raises(EmbedError, match='rebuild the index'):
        search(index, 'sales', ollama.url)


def test_ties_keep_index_order():
    index = {'chunks': [{'id': 'a', 'vector': [1, 0]}, {'id': 'b', 'vector': [1, 0]}]}
    assert [c['id'] for _, c in top(index, [1, 0], 2)] == ['a', 'b']


def test_the_block():
    text = block([(0.8123, {'text': 'Table t (1 rows).'}), (0.5, {'text': 't row 1: a 1'})])
    assert text.splitlines() == [
        '<retrieved-context>', "Passages retrieved from the database for the user's message, most similar first:",
        '', '[1] (similarity 0.812)', 'Table t (1 rows).', '', '[2] (similarity 0.500)', 't row 1: a 1',
        '</retrieved-context>']
    assert block([]) == ''


def test_an_unreachable_server_is_an_embed_error(db):
    with pytest.raises(EmbedError):
        build(db, 'http://127.0.0.1:9')
