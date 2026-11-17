import pytest

import xml.etree.ElementTree as ET

from dataset_skill.notation import (build_declaration, build_expanded_form, declaration, expand_prompt,
                                    find_notations, instruction_text, read_forms, read_notation_key,
                                    read_skill_name)


def notations(prompt):
    return [n for n, _ in find_notations(prompt, 'ds')]


# ── Front matter ─────────────────────────────────────────────────────────────

def test_key_and_name_come_from_skill_md():
    assert read_notation_key() == 'ds'
    assert read_skill_name() == 'dataset'


# ── Finding ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('prompt, expected', [
    ('ds:sales', ['ds:sales']),
    ('How many rows are in ds:sales?', ['ds:sales']),
    ('How many rows are in `ds:sales`?', ['ds:sales']),
    ('(ds:sales)', ['ds:sales']),
    ('[ds:sales]', ['ds:sales']),
    ('{ds:sales}', ['ds:sales']),
    ('"ds:sales"', ['ds:sales']),
    ("'ds:sales'", ['ds:sales']),
    ('ds:sales.', ['ds:sales']),
    ('ds:sales, then ds:shops; done', ['ds:sales', 'ds:shops']),
    ("ds:sales's columns", ['ds:sales']),
    ('`ds:sales`s columns', ['ds:sales']),
    ('ds:sales: what is in it', ['ds:sales']),
    ('ds:sales:schema', ['ds:sales:schema']),
    ('ds:sales:first?', ['ds:sales:first']),
    ('ds:sales:first:10.', ['ds:sales:first:10']),
    ('ds:sales:9', ['ds:sales:9']),          # a later number is a segment (resolving it gives an error)
    ('ds:10 rows', []),
    ('ds:sales:first:10x', []),
    ('ds:a:b:c', ['ds:a:b:c']),
    ('line one\nds:sales', ['ds:sales']),
])
def test_finds(prompt, expected):
    assert notations(prompt) == expected


@pytest.mark.parametrize('prompt', [
    'ds',                     # a bare key is not a notation
    'the ds column',
    'ds:',
    'ds: sales',
    'ids:sales',              # must start at a boundary
    'a.ds:sales',
    'ds:sales-2024',          # a hyphen straight after a segment
    'ds:café',                # cut short at a non-ASCII letter
    'ds:9sales',              # a segment cannot start with a digit
    'ds:9',                   # nor can the first be a number
    'dsx:sales',
    'DS:sales',               # the key is case-sensitive
])
def test_does_not_find(prompt):
    assert notations(prompt) == []


def test_payload_and_duplicates():
    assert find_notations('ds:sales:schema and `ds:sales:schema` and ds:shops', 'ds') == [
        ('ds:sales:schema', 'sales:schema'), ('ds:shops', 'shops')]


def test_case_of_the_payload_is_kept_as_typed():
    assert find_notations('ds:Sales', 'ds') == [('ds:Sales', 'Sales')]


# ── Expanded forms ───────────────────────────────────────────────────────────

def test_expanded_form_format():
    assert build_expanded_form('ds:sales', 'expanded', 'line one\nline <two>', 'dataset') == (
        '<skill-notation skill="dataset" key="ds">\n'
        '  <notation>ds:sales</notation>\n'
        '  <expanded>\n'
        '    line one\n'
        '    line &lt;two&gt;\n'
        '  </expanded>\n'
        '</skill-notation>')


def test_instruction_element_comes_before_the_content():
    form = build_expanded_form('ds:sales', 'expanded', 'text', 'dataset', instruction='link')
    assert form.splitlines()[2] == (
        "  <instruction>This is what ds:sales in the user's message refers to. "
        "Answer from it.</instruction>")
    error = build_expanded_form('ds:sale', 'error', 'text', 'dataset', instruction='link')
    assert error.splitlines()[2] == (
        "  <instruction>ds:sale in the user's message could not be resolved. "
        "Say so; do not guess what it refers to.</instruction>")
    assert error.splitlines()[3] == '  <error>'


def test_expand_prompt(backend):
    out = expand_prompt('Compare `ds:sales` with ds:shop.', backend)
    forms = out.split('\n<skill-notation')
    assert len(forms) == 2
    assert '<notation>ds:sales</notation>' in forms[0] and '<expanded>' in forms[0]
    assert '<notation>ds:shop</notation>' in forms[1] and '<error>' in forms[1]
    assert 'Did you mean: shops?' in forms[1]
    assert 'instruction' not in out


def test_expand_prompt_without_notations(backend):
    assert expand_prompt('nothing to see', backend) == ''


def test_expand_prompt_without_a_database():
    out = expand_prompt('ds:sales', None)
    assert '<error>' in out and 'DATASET_SKILL_DB' in out


# ── ds:sql ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('prompt, expected', [
    ("ds:sql`SELECT 1`", [('ds:sql`SELECT 1`', 'sql`SELECT 1`')]),
    ("What does ds:sql`SELECT * FROM sales WHERE shop = 'AAA'` return?",
     [("ds:sql`SELECT * FROM sales WHERE shop = 'AAA'`", "sql`SELECT * FROM sales WHERE shop = 'AAA'`")]),
    ("(ds:sql`SELECT 1`)", [('ds:sql`SELECT 1`', 'sql`SELECT 1`')]),
    ("ds:SQL`SELECT 1`", [('ds:SQL`SELECT 1`', 'SQL`SELECT 1`')]),
    # nothing inside the span is another notation
    ("ds:sql`SELECT 'ds:sales' AS x` and ds:shops",
     [("ds:sql`SELECT 'ds:sales' AS x`", "sql`SELECT 'ds:sales' AS x`"), ('ds:shops', 'shops')]),
    # two queries that differ only in WHERE are two notations
    ("ds:sql`SELECT 1 WHERE 1` vs ds:sql`SELECT 1 WHERE 0`",
     [('ds:sql`SELECT 1 WHERE 1`', 'sql`SELECT 1 WHERE 1`'), ('ds:sql`SELECT 1 WHERE 0`', 'sql`SELECT 1 WHERE 0`')]),
    # a mention in inline code: the next backtick closes the code, not a parameter
    ("In `ds:sql`, what goes after it?", [('ds:sql', 'sql')]),
    # no span: still found, so it can say how to write one
    ("ds:sql on its own", [('ds:sql', 'sql')]),
    ("ds:sql:x", [('ds:sql:x', 'sql:x')]),
    # the span ends at the line
    ("ds:sql`SELECT 1\n` x", [('ds:sql', 'sql')]),
])
def test_finds_sql(prompt, expected):
    assert find_notations(prompt, 'ds') == expected


def test_sql_and_other_notations_keep_their_order():
    assert notations("ds:sales then ds:sql`SELECT 1` then ds:shops:schema") == [
        'ds:sales', 'ds:sql`SELECT 1`', 'ds:shops:schema']


def test_sql_expands_to_rows_and_bad_sql_to_an_error(backend):
    out = expand_prompt("ds:sql`SELECT code FROM shops ORDER BY code`", backend, skill='dataset')
    assert '<expanded>' in out and 'Query: SELECT code FROM shops ORDER BY code' in out
    assert '2 rows:' in out and 'AAA' in out and 'BBB' in out
    assert '<error>' in expand_prompt("ds:sql`SELECT nope FROM shops`", backend, skill='dataset')
    usage = expand_prompt("what is ds:sql?", backend, skill='dataset')
    assert '<error>' in usage and 'SELECT in backticks' in usage
    assert '<error>' in expand_prompt("ds:sql:sales", backend, skill='dataset')


def test_role_wording_says_the_data_is_looked_up_and_nothing_is_left_to_fetch():
    assert instruction_text('ds:sales', 'expanded', 'role') == (
        "This is the data ds:sales in the user's message refers to, already looked up. "
        'Your role is to evaluate it: answer from it. There is nothing more to fetch.')
    assert 'could not be resolved' in instruction_text('ds:sale', 'error', 'role')
    with pytest.raises(ValueError):
        build_expanded_form('ds:sales', 'expanded', 'text', 'dataset', instruction='loud')


def test_block_carries_the_key_it_was_found_with(backend):
    out = expand_prompt('x:sales', backend, key='x')
    assert out.startswith('<skill-notation skill="dataset" key="x">')


# ── Declaration ──────────────────────────────────────────────────────────────

def test_forms_come_from_skill_md_front_matter():
    patterns = [p for p, _ in read_forms()]
    assert patterns == ['ds:{table}', 'ds:{table}:schema', 'ds:{table}:first', 'ds:{table}:first:{n}', 'ds:sql`{select}`']
    assert all(d for _, d in read_forms())


def test_declaration_is_well_formed_and_parses_back():
    root = ET.fromstring(declaration())
    assert root.tag == 'skill-notation-key' and root.attrib == {'skill': 'dataset', 'key': 'ds'}
    assert [f.findtext('pattern') for f in root.findall('form')] == [p for p, _ in read_forms()]
    assert [f.findtext('description') for f in root.findall('form')] == [d for _, d in read_forms()]
    assert ET.fromstring(declaration(descriptions=False)).find('form/description') is None


def test_front_matter_forms_optional_and_multiline_descriptions(tmp_path):
    skill_md = tmp_path / 'SKILL.md'
    skill_md.write_text("""---
name: things
description: x
metadata:
  notation-key: "th"
  author: "someone"
  "th:{name}": "one line, with <angle> & ampersand"
  "th:{name}:all": ""
  'th:{name}:notes': |
    first line
      indented line

    after a blank line
  "other:{x}": "not this key's"
---
body
""")
    forms = read_forms(skill_md)
    assert forms == [('th:{name}', 'one line, with <angle> & ampersand'), ('th:{name}:all', ''),
                     ('th:{name}:notes', 'first line\n  indented line\n\nafter a blank line')]
    text = declaration(skill_md=skill_md)
    root = ET.fromstring(text)
    assert root.attrib == {'skill': 'things', 'key': 'th'}
    described = [f.findtext('description') for f in root.findall('form')]
    assert described[0] == 'one line, with <angle> & ampersand' and described[1] is None
    assert [line.strip() for line in described[2].strip().splitlines()] == [
        'first line', 'indented line', '', 'after a blank line']


def test_no_forms_no_declaration():
    assert build_declaration('dataset', 'ds', []) == ''



# ── Escaped notations: a mention, not a use ──────────────────────────────────

@pytest.mark.parametrize('prompt', [
    r'Talk about \ds:sales:first please',
    r'Talk about \ds:sales:first:3 please',
    r'In `\ds:sales`, what does the colon do?',
    r'(\ds:sales)',
    r'\ds:sql`SELECT * FROM sales`',
    r'\ds:sql`SELECT * FROM t WHERE x = ''ds:sales''`',
])
def test_an_escaped_notation_is_not_found(prompt):
    assert find_notations(prompt, 'ds') == []


def test_an_escaped_notation_sits_beside_a_real_one(backend):
    assert notations(r'Compare \ds:sales with ds:shops') == ['ds:shops']
    out = expand_prompt(r'What is \ds:sales:first for? Also ds:shops.', backend)
    assert out.count('<skill-notation ') == 1 and '<notation>ds:shops</notation>' in out


def test_brace_placeholders_are_never_a_notation():
    assert find_notations('Write ds:{table}:first, ds:{table}:first:{n} or ds:sql`{select}`', 'ds') == []
