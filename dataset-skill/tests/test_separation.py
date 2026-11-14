"""The skill must not know about the dataset or the eval it is used in.

Nothing under dataset-skill/ may refer to the repository's data or eval directories, or to the
fixture's tables. Then the skill could be lifted into its own repository unchanged.
"""

import re
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]

# Built from pieces so that this file does not trip its own check.
FORBIDDEN = re.compile('|'.join([
    r'(?<![\w.-])' + 'data' + r'/',
    r'(?<![\w.-])' + 'eval' + r'/',
    'gh' + 'cn',
    'observ' + 'ations',
    'stat' + 'ions',
]), re.I)


def test_skill_does_not_refer_to_the_dataset_or_the_eval():
    offences = []
    for path in SKILL.rglob('*'):
        if not path.is_file() or '__pycache__' in path.parts or path.suffix == '.pyc':
            continue
        for number, line in enumerate(path.read_text(errors='replace').splitlines(), 1):
            if FORBIDDEN.search(line):
                offences.append(f'{path.relative_to(SKILL)}:{number}: {line.strip()}')
    assert offences == []
