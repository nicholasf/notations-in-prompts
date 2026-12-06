"""The casebook (eval/casebook.py) and the scorer: what a cases.toml may hold, for any dataset.

Each dataset's own cases are checked against answers a model might give in test_cases_us.py and
test_cases_au.py.
"""

import pytest

import casebook

BOOK = casebook.load()      # the dataset conftest selects, where a test needs a real casebook


# ── cases.toml validation ────────────────────────────────────────────────────

def write(tmp_path, text):
    path = tmp_path / 'cases.toml'
    path.write_text('database = "ghcn.sqlite"\n[[variant]]\nid = "v"\ndeclaration = "off"\ninstruction = "off"\n' + text.replace('[[case]]\n', '[[case]]\ngroup = "read"\n'))
    return path


@pytest.mark.parametrize('case, message', [
    ('[[case]]\nid = "a"\nprompt = "p"\nchecks = []\n', 'no checks'),
    ('[[case]]\nid = "a"\nprompt = "p"\nchecks = [{ contains = "x" }]\n', 'needs a `why`'),
    ('[[case]]\nid = "a"\nprompt = "p"\nchecks = [{ contains = "x", regex = "y", why = "w" }]\n', 'exactly one'),
    ('[[case]]\nid = "a"\nprompt = "p"\nchecks = [{ regex = "(", why = "w" }]\n', 'bad regex'),
    ('[[case]]\nid = "a"\nprompt = "p"\nchecks = [{ contains = "x", why = "w" }]\n' * 2, 'duplicate case'),
    ('[[case]]\nid = "A b"\nprompt = "p"\nchecks = [{ contains = "x", why = "w" }]\n', 'lowercase'),
    ('[[case]]\nid = "a"\nprompt = "p"\ndatabase = "absent.sqlite"\nchecks = [{ contains = "x", why = "w" }]\n', 'no database'),
    ('[[case]]\nid = "a"\nprompt = "p"\ntypo = 1\nchecks = [{ contains = "x", why = "w" }]\n', 'unknown keys'),
])
def test_invalid_cases_are_rejected(tmp_path, case, message):
    with pytest.raises(casebook.CaseError, match=message):
        casebook.load(write(tmp_path, case))


def test_cells_cover_every_case_in_its_variants():
    cells, in_sessions = list(BOOK.cells()), list(BOOK.cells(sessions=True))
    for case in BOOK.cases:
        wanted = case.variants or tuple(v.id for v in BOOK.variants)
        assert [v.id for c, v in in_sessions if c.id == case.id] == list(wanted)
        assert [v.id for c, v in cells if c.id == case.id] == ([] if case.sessions_only else list(wanted))


def test_a_case_can_only_name_known_variants(tmp_path):
    bad = tmp_path / 'cases.toml'
    bad.write_text('[[variant]]\nid = "a"\ndeclaration = "off"\ninstruction = "off"\n'
                   '[[case]]\nid = "x"\ngroup = "read"\nprompt = "p"\ndatabase = "ghcn.sqlite"\nvariants = ["b"]\n'
                   'checks = [{ contains = "y", why = "w" }]\n')
    with pytest.raises(casebook.CaseError, match='unknown variants'):
        casebook.load(bad)


@pytest.mark.parametrize('variant, message', [
    ('declaration = "loud"\ninstruction = "off"\n', 'declaration must be one of'),
    ('declaration = "off"\ninstruction = true\n', 'instruction must be one of'),
    ('declaration = "off"\ninstruction = "off"\nhint = true\n', 'unknown keys'),
])
def test_invalid_variants_are_rejected(tmp_path, variant, message):
    path = tmp_path / 'cases.toml'
    path.write_text('[[variant]]\nid = "v"\n' + variant + '[[case]]\nid = "a"\ngroup = "read"\nprompt = "p"\n'
                    'database = "ghcn.sqlite"\nchecks = [{ contains = "x", why = "w" }]\n')
    with pytest.raises(casebook.CaseError, match=message):
        casebook.load(path)


def test_one_approach_per_pattern_the_skill_with_the_declaration_and_the_role_line_and_rag():
    assert [(v.id, v.pattern, v.declaration, v.instruction, v.contexts) for v in BOOK.variants] == [
        ('approach', 'skill', 'described', 'role', ()),
        ('tool', 'tool', 'off', 'off', ('pi',)),
        ('mcp', 'mcp', 'off', 'off', ('pi', 'claude-code')),
        ('tool-role', 'tool', 'off', 'role', ('pi',)),
        ('mcp-role', 'mcp', 'off', 'role', ('pi', 'claude-code')),
        ('rag', 'rag', 'off', 'off', ('pi', 'claude-code'))]


@pytest.mark.parametrize('text, message', [
    ('id = "v"\npattern = "rerank"\n', 'pattern must be one of'),
    ('id = "v"\npattern = "tool"\ndeclaration = "described"\n', 'belongs to the skill pattern'),
    ('id = "v"\npattern = "mcp"\ninstruction = "link"\n', 'instruction must be one of off, role'),
    ('id = "v"\npattern = "rag"\ninstruction = "role"\n', 'no instruction line'),
    ('id = "v"\npattern = "mcp"\ncontexts = ["goose"]\n', 'unknown contexts'),
])
def test_bad_pattern_variants(tmp_path, text, message):
    path = tmp_path / 'cases.toml'
    path.write_text('[[variant]]\n' + text + '[[case]]\nid = "a"\ngroup = "read"\nprompt = "p"\n'
                    'database = "ghcn.sqlite"\nchecks = [{ contains = "x", why = "w" }]\n')
    with pytest.raises(casebook.CaseError, match=message):
        casebook.load(path)


def test_every_case_has_a_known_group(tmp_path):
    assert {c.group for c in BOOK.cases} == set(casebook.GROUPS)
    path = tmp_path / 'cases.toml'
    path.write_text('[[variant]]\nid = "v"\ndeclaration = "off"\ninstruction = "off"\n[[case]]\nid = "a"\n'
                    'group = "nope"\nprompt = "p"\ndatabase = "ghcn.sqlite"\nchecks = [{ contains = "x", why = "w" }]\n')
    with pytest.raises(casebook.CaseError, match='group must be one of'):
        casebook.load(path)


def test_the_declaration_case_has_no_notation_and_the_first_cases_are_unambiguous():
    from dataset_skill.notation import find_notations
    assert find_notations(BOOK.case('declaration-read').prompt, 'ds') == []
    assert BOOK.case('first').prompt.startswith('Among the rows `ds:observations:first` shows')
    assert BOOK.case('counterfactual').prompt == BOOK.case('first').prompt


def test_the_escaped_mention_gets_no_block():
    from dataset_skill.notation import find_notations
    assert find_notations(BOOK.case('escaped-mention').prompt, 'ds') == []
    assert '\\ds:stations:first' in BOOK.case('escaped-mention').prompt
