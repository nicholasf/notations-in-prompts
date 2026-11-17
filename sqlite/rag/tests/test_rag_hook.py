import json

from sqlite_rag import hook
from sqlite_rag.index import build, write


def env(db, ollama, tmp_path, **more):
    path = tmp_path / 'index.json'
    write(build(db, ollama.url), path)
    return {'SQLITE_RAG_INDEX': str(path), 'SQLITE_RAG_OLLAMA': ollama.url, **more}


def test_text_format(db, ollama, tmp_path):
    out, err = hook.run('text', 'which shop is in Brayford?', env(db, ollama, tmp_path, SQLITE_RAG_TOP_K='2'))
    assert err == '' and out.startswith('<retrieved-context>') and out.count('(similarity ') == 2


def test_claude_format(db, ollama, tmp_path):
    out, _ = hook.run('claude', json.dumps({'prompt': 'which shop is in Brayford?'}), env(db, ollama, tmp_path))
    context = json.loads(out)['hookSpecificOutput']
    assert context['hookEventName'] == 'UserPromptSubmit' and 'shops row 2' in context['additionalContext']


def test_an_empty_message_adds_nothing(db, ollama, tmp_path):
    assert hook.run('text', '  ', env(db, ollama, tmp_path)) == ('', '')
    assert hook.run('claude', 'not json', env(db, ollama, tmp_path)) == ('', '')


def test_failures_add_nothing_and_say_why(db, ollama, tmp_path):
    out, err = hook.run('text', 'q', {})
    assert out == '' and 'SQLITE_RAG_INDEX is not set' in err
    out, err = hook.run('text', 'q', env(db, ollama, tmp_path, SQLITE_RAG_TOP_K='five'))
    assert out == '' and 'whole number' in err
    out, err = hook.run('text', 'q', {'SQLITE_RAG_INDEX': str(tmp_path / 'none.json'), 'SQLITE_RAG_OLLAMA': ollama.url})
    assert out == '' and 'cannot read the index' in err
