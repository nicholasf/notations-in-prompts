"""The RAG pattern stands alone: it imports nothing from the other patterns, and knows nothing
about the dataset or the eval it is used in."""

import re
from pathlib import Path

RAG = Path(__file__).resolve().parents[1]

# Built from pieces so that this file does not trip its own check.
FORBIDDEN = re.compile('|'.join([
    'dataset' + '_skill', 'sqlite' + '_skill', 'sqlite' + '_mcp', 'sqlite' + '_tool', 'dataset' + '-skill', 'dataset' + '/skill',
    r'(?<![\w.-])' + 'data' + r'/',
    r'(?<![\w.-])' + 'eval' + r'/',
    'gh' + 'cn',
    'observ' + 'ations',
    'stat' + 'ions',
]), re.I)


def test_the_rag_pattern_stands_alone():
    offences = []
    for path in RAG.rglob('*'):
        if not path.is_file() or '__pycache__' in path.parts or path.suffix == '.pyc':
            continue
        for number, line in enumerate(path.read_text(errors='replace').splitlines(), 1):
            if FORBIDDEN.search(line):
                offences.append(f'{path.relative_to(RAG)}:{number}: {line.strip()}')
    assert offences == []
