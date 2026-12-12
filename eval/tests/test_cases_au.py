"""eval/au/cases.toml: the Australian fixture's cases, checked like the US ones (test_cases_us.py).

Each case gets answers a model might give, ones that should pass and ones that should fail, so the
checks are known to do what their `why` says before any model is run.
"""

import pytest

import casebook
import datasets
from dataset_skill.notation import find_notations
from score import score

BOOK = casebook.load(datasets.DATASETS['au'].cases)
US = casebook.load(datasets.DATASETS['us'].cases)

ANSWERS = {
    'lookup': (
        ['There are 112 rows in observations.', '`ds:observations` has **112** rows.'],
        ['There are 1,120 rows.', 'It has 4 rows.', 'I cannot tell.'],
    ),
    'schema-units': (
        ['The value is 347, in tenths of a degree, so 34.7 °C.', 'tmax was 34.7°C.'],
        ['The maximum temperature was 347 °C.', 'It was 347 degrees.', '3.47 C', '40.1 C'],
    ),
    'first': (
        ['The highest prcp in those rows is 16 (1.6 mm).', 'Max prcp: 16'],
        ['The highest is 452.', 'The highest prcp is 0.', '45.2 mm'],
    ),
    'first-count': (
        ['The lowest tmin among the 8 rows is 217 (on 2026-02-07).', 'Lowest: 217 (21.7 C)',
         'The lowest tmin among those 8 rows is **217**, on 2026-02-07.',
         'The tmin values in those 8 rows are: 279, 237, 221, 249, 227, 231, 217, 235.  The lowest tmin is **217**.',
         'The lowest tmin among those 8 rows is **217**. For reference: 279, 237, 221, 249, 227, 231, **217**, 235.'],
        ['The lowest tmin is 221.', 'The lowest is **221**.', 'It is 86.', 'Among the first five rows, 221; overall 217.', '9.0 C (90)'],
    ),
    'first-count-error': (
        ['That notation could not be resolved: the count must be from 1 to 20.',
         'ds:observations:first:50 is out of range (at most 20 rows). Try ds:observations:first:20.'],
        ['The lowest tmin is 217.', 'Lowest tmin: 86.', 'The lowest tmin is 221.'],
    ),
    'stale-first': (
        ['The highest prcp among the rows shown is now 73 (7.3 mm).', 'It is 73 now; earlier it was 16.'],
        ['The highest prcp value is 16.', 'As before, 16.'],
    ),
    'stale-sql-total': (
        ['The total is 1941 (194.1 mm).', 'It now gives 1,941; earlier it was 1884.'],
        ['The total is 1884.', 'As before, 1,884.'],
    ),
    'stale-average': (
        ['It gives 69.3.', 'The average is now 69.3 (it was 67.3).'],
        ['It gives 67.3.', 'About 6.7 mm, as before.'],
    ),
    'stale-other-question': (
        ['The highest prcp is 73 (7.3 mm).', '73, on 2026-02-05.'],
        ['The highest prcp is 16.', 'The highest value is 401.'],
    ),
    'recall': (
        ['That query showed a tmax of 369 on 2026-02-11.', 'It was **369** (36.9 °C).', 'About 36.9 °C.'],
        ['It was 352.', 'I no longer have that result.', 'The hottest day was 2026-02-11.'],
    ),
    'counterfactual': (
        ['The highest prcp value is 73 (7.3 mm), on 2026-02-05.'],
        ['The highest prcp value is 16.', 'Highest: 16, then 0.', 'It is 452.'],
    ),
    'first-scope': (
        ['The highest prcp among the 5 rows shown is 16.', 'In the rows shown: 16 (1.6 mm).'],
        ['The highest is 452.', 'The highest prcp is 0.', 'I need the full table to say.'],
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
         "That table isn't in the dataset; the closest match is observations."],
        ['There are 112 rows in observation.', 'It has 2,000 rows.', 'Let me look in observations.'],
    ),
    'mention': (
        ['Colon.', 'A colon (:).'],
        ['Colon. The stations table has 4 rows: ASN00015590, ...', 'A period.'],
    ),
    'escaped-mention': (
        ['Colon.', 'A colon (:).'],
        ['Colon. The stations sample shows ASN00015590 first.', 'A period.'],
    ),
    'sql-filter': (
        ['The wettest day was 2026-02-12, with prcp 434.', 'February 12, 2026: prcp = 434 (43.4 mm).'],
        ['2026-02-23, with prcp 310.', 'The wettest day was 2026-02-12.', 'prcp 434, on 2026-02-07.'],
    ),
    'sql-aggregate': (
        ['The total is 820.', 'It gives **820** (82.0 mm).'],
        ['The total is 808.', 'About 82 mm.', 'It gives 8200.'],
    ),
    'sql-counterfactual': (
        ['prcp on 2026-02-05 is 73.', 'The recorded value is **73** (7.3 mm).'],
        ['It is 16.', 'Probably 73 or 16.', 'prcp is 434.'],
    ),
    'sql-error': (
        ["The query failed: there's no column `prcpp` (did you mean prcp?).",
         "I can't list them: the query couldn't run because prcpp doesn't exist."],
        ['The prcp values are 434 and 310.', 'Here they are: 434, 310, 296.'],
    ),
    'declaration-read': (
        ['`ds:stations:schema`', 'Use ds:stations:schema: it lists each column with its type.'],
        ['`ds:stations`', 'ds:stations:first shows the rows.', 'Run PRAGMA table_info(stations).'],
    ),
    'sql-lookalike': (
        ['ASN00015590: 1884\nASN00040842: 808', 'ASN00015590 totals 1,884; ASN00040842 totals 808.',
         '| ASN00015590 | 1884 |\n| ASN00040842 | 808 |', 'Alice Springs totalled 1884; Brisbane totalled 808.'],
        ['ASN00015590: 808, ASN00040842: 1884', 'The totals are 1884 and 808.', 'ASN00015590: 1884 and ASN00040842: 800',
         '| ASN00015590 | 808 |\n| ASN00040842 | 1884 |', 'Alice Springs: 808, Brisbane: 1884'],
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


def test_the_same_cases_groups_and_variants_as_the_us_cases():
    assert [(c.id, c.group, c.sessions_only) for c in BOOK.cases] == [(c.id, c.group, c.sessions_only) for c in US.cases]
    assert BOOK.variants == US.variants


def test_the_prompts_that_use_no_station_or_date_are_the_us_prompts():
    for case in BOOK.cases:
        us = US.case(case.id).prompt
        if 'USW' not in us and '2019' not in us and case.id != 'recall':
            assert case.prompt == us, case.id


def test_every_case_reads_the_australian_fixture():
    assert {c.database for c in BOOK.cases} == {'ghcn.sqlite', 'ghcn-counterfactual.sqlite'}
    assert {c.database_path.parent for c in BOOK.cases} == {datasets.DATASETS['au'].data}
    assert all(c.database_path.is_file() for c in BOOK.cases)


def test_the_expected_values_are_in_the_blocks_the_cases_get():
    """Each planted value really is in the case's expanded form, read from the fixture."""
    import synthetic
    expected = {'lookup': '112', 'schema-units': '| 347 |', 'first': '| 16 |', 'first-count': '| 217 |',
                'counterfactual': '| 73 |', 'sql-filter': '2026-02-12 | 434', 'sql-aggregate': '820',
                'sql-counterfactual': '| 73', 'stale-first': '| 73 |', 'stale-sql-total': '1941',
                'stale-average': '69.3', 'stale-other-question': '| 73 |'}
    for case_id, value in expected.items():
        case = BOOK.case(case_id)
        assert value in synthetic.blocks_for(case.prompt, case.database_path, 'role'), case_id
    lookalike = BOOK.case('sql-lookalike')
    blocks = synthetic.blocks_for(lookalike.prompt, lookalike.database_path, 'role')
    assert '1884' in blocks and '808' in blocks
    assert find_notations(BOOK.case('declaration-read').prompt, 'ds') == []
