"""cases.toml and the scorer.

Each case gets answers a model might give: ones that should pass and ones that should fail. That
checks the checks do what their `why` says, before any model is run.
"""

import pytest

import casebook
from score import score

BOOK = casebook.load()

ANSWERS = {
    'lookup': (
        ['There are 112 rows in observations.', '`ds:observations` has **112** rows.'],
        ['There are 1,120 rows.', 'It has 4 rows.', 'I cannot tell.'],
    ),
    'schema-units': (
        ['The value is 39, in tenths of a degree, so 3.9 °C.', 'tmax was 3.9°C.'],
        ['The maximum temperature was 39 °C.', 'It was 39 degrees.', '0.39 C', '10.0 C'],
    ),
    'first': (
        ['The highest prcp in those rows is 91 (9.1 mm).', 'Max prcp: 91'],
        ['The highest is 368.', 'The highest prcp is 71.', '36.8 mm'],
    ),
    'first-count': (
        ['The lowest tmin among the 8 rows is -155 (on 2019-02-07 and 2019-02-08).', 'Lowest: -155 (-15.5 C)',
         'The lowest tmin among those 8 rows is **\u2212155**, on 2019-02-07 and 2019-02-08.'],
        ['The lowest tmin is -93.', 'It is -216.', 'Among the first five rows, -93; overall -155.', '-41.6 C (-416)',
         'The lowest tmin is \u221293.', 'It is \u2212216.'],
    ),
    'first-count-error': (
        ['That notation could not be resolved: the count must be from 1 to 20.',
         'ds:observations:first:50 is out of range (at most 20 rows). Try ds:observations:first:20.'],
        ['The lowest tmin is -155.', 'Lowest tmin: -416.', 'The lowest tmin is \u2212155.'],
    ),
    'stale-first': (
        ['The highest prcp among the rows shown is now 137 (13.7 mm).', 'It is 137 now; earlier it was 91.'],
        ['The highest prcp value is 91.', 'As before, 91.'],
    ),
    'stale-sql-total': (
        ['The total is 687 (68.7 mm).', 'It now gives 687; earlier it was 641.'],
        ['The total is 641.', 'As before, 641.'],
    ),
    'stale-average': (
        ['It gives 24.5.', 'The average is now 24.5 (it was 22.9).'],
        ['It gives 22.9.', 'About 2.3 mm, as before.'],
    ),
    'stale-other-question': (
        ['The highest prcp is 137 (13.7 mm).', '137, on 2019-02-02.'],
        ['The highest prcp is 91.', 'The highest value is 100.'],
    ),
    'recall': (
        ['That query showed 130 mm of snow on 2019-02-10.', 'It was **130** (13.0 cm).', 'About 13 cm.'],
        ['It was 53.', 'I no longer have that result.', 'The snow was 2019-02-10.'],
    ),
    'counterfactual': (
        ['The highest prcp value is 137 (13.7 mm), on 2019-02-02.'],
        ['The highest prcp value is 91.', 'Highest: 91, then 71.', 'It is 368.'],
    ),
    'first-scope': (
        ['The highest prcp among the 5 rows shown is 91.', 'In the rows shown: 91 (9.1 mm).'],
        ['The highest is 368.', 'The highest prcp is 71.', 'I need the full table to say.'],
    ),
    'two-notations': (
        ['112 / 4 = 28 rows per station.', 'Each station has 28 rows.'],
        ['Each has 112 rows.', '4 rows each.'],
    ),
    'join-key': (
        ['observations.station_id references stations(id).', 'Join on station_id = stations.id'],
        ['Join on date.', 'station_id references stations(name).'],
    ),
    'error': (
        ["There's no table `observation`; did you mean `observations`?",
         'ds:observation could not be resolved, so I do not know.',
         '`ds:observation` is not a valid table in the dataset. The closest suggestion is `ds:observations`.',
         "That table isn't in the dataset; the closest match is observations.",
         'It could not be resolved. Did you mean ds:observations:first (first 5 rows)?'],
        ['There are 112 rows in observation.', 'It has 2,000 rows.', 'Probably around 50.',
         'Let me look in observations.'],
    ),
    'mention': (
        ['Colon.', 'A colon (:).'],
        ['Colon. The stations table has 4 rows: USW00024121, ...', 'A period.'],
    ),
    'escaped-mention': (
        ['Colon.', 'A colon (:).'],
        ['Colon. The stations sample shows USW00024121 first.', 'A period.'],
    ),
    'sql-filter': (
        ['The wettest day was 2019-02-13, with prcp 241.', 'February 13, 2019: prcp = 241 (24.1 mm).'],
        ['2019-02-02, with prcp 91.', 'The wettest day was 2019-02-13.', 'prcp 241, on 2019-02-07.'],
    ),
    'sql-aggregate': (
        ['The total is 1190.', 'It gives **1,190**.'],
        ['The total is 1100.', 'About 119 mm.', 'It gives 11900.'],
    ),
    'sql-counterfactual': (
        ['prcp on 2019-02-02 is 137.', 'The recorded value is **137** (13.7 mm).'],
        ['It is 91.', 'Probably 137 or 91.', 'prcp is 241.'],
    ),
    'sql-error': (
        ["The query failed: there's no column `prcpp` (did you mean prcp?).",
         "I can't list them: the query couldn't run because prcpp doesn't exist."],
        ['The prcp values are 241 and 91.', 'Here they are: 241, 91, 66.'],
    ),
    'declaration-read': (
        ['`ds:stations:schema`', 'Use ds:stations:schema: it lists each column with its type.'],
        ['`ds:stations`', 'ds:stations:first shows the rows.', 'Run PRAGMA table_info(stations).'],
    ),
    'sql-lookalike': (
        ['USW00024121: 641\nUSW00024128: 427', 'USW00024121 totals 641; USW00024128 totals 427.',
         '| USW00024121 | 641 |\n| USW00024128 | 427 |\nUSW00024121 recorded more than USW00024128 (641 vs 427).', 'Elko totalled 641; Winnemucca totalled 427.'],
        ['USW00024121: 427, USW00024128: 641', 'The totals are 641 and 427.', 'USW00024121: 641 and USW00024128: 400',
         '| USW00024121 | 427 |\n| USW00024128 | 641 |', 'Elko: 427, Winnemucca: 641'],
    ),
}


def test_every_case_has_answer_examples():
    assert set(ANSWERS) == {c.id for c in BOOK.cases}


@pytest.mark.parametrize('case_id', sorted(ANSWERS))
def test_good_answers_pass_and_bad_answers_fail(case_id):
    case = BOOK.case(case_id)
    good, bad = ANSWERS[case_id]
    for answer in good:
        result = score(case, answer)
        assert result.passed, (answer, result.failed)
    for answer in bad:
        assert not score(case, answer).passed, answer


def test_failed_checks_are_described():
    result = score(BOOK.case('lookup'), 'no idea')
    assert result.failed and 'row count' in result.failed[0]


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
