"""Finding ds notations in a prompt and building their expanded forms.

A notation is the key (`ds`, from SKILL.md front matter) followed by an `:identifier` segment,
where an identifier is [A-Za-z_][A-Za-z0-9_]*, then any number of segments that are identifiers
or numbers (a number is a parameter, such as a count):

    ds:sales   ds:sales:schema   ds:sales:first   ds:sales:first:10

It starts at the start of the prompt, after whitespace, or after an opening delimiter
(` ( [ { " '), so `ids:x` is not one but `ds:x` in backticks is. It ends at the first
character that cannot continue an identifier, so closing backticks and sentence punctuation
are never part of it. Every segment is captured (`ds:a:b:c` is resolved, and fails, as typed
rather than being cut short). A hyphen or a non-ASCII letter straight after a segment, or a
colon followed by a letter or hyphen that cannot start a segment, means it is not a
notation; so does a number as the first segment (`ds:10`). A bare `ds` is not one.

A backslash straight before the key escapes it: `\\ds:sales:first` is a mention of the notation,
not a use, so the hook leaves it alone (no block, no error). That is how a prompt talks about a
concrete notation, for example in documentation. A notation written with brace placeholders
is never one either: `ds:{table}` because `{` cannot start a segment, and ds:sql`{select}`
because a lone placeholder in the backticks documents the form rather than giving a query. The hook cannot remove the
backslash from the user's message, so the model sees it as typed.

`ds:sql` takes its parameter differently: a SELECT in backticks straight after it,

    ds:sql`SELECT shop, amount FROM sales WHERE shop = 'AAA'`

The span runs to the next backtick on the same line, so the SQL cannot contain a backtick
(quote identifiers with double quotes). Nothing inside the span is read as another notation.
When `ds:sql` itself follows a backtick (`` `ds:sql` ``, a mention in inline code), the next
backtick closes that code and is not a parameter. `ds:sql` without a span, or `ds:sql:x`,
resolves to an error that says how to write it. `sql` is reserved: it never names a table.

Each notation's expanded form is added after the prompt in a <notation> block, the notation as
written in its ref attribute:

    <notation source="dataset" key="ds" ref="ds:sales">
      <expanded>
        Table sales: 7 rows.
        ...
      </expanded>
    </notation>

An unresolvable notation gets <error> in place of <expanded>. An optional <instruction>
element, saying how the block relates to the notation, comes before <expanded> or <error>, in one
of two wordings (INSTRUCTIONS): `link` states the link; `role` also says the data is already
looked up and that the model's role is to evaluate it.

The key is declared once per session by a <notation-key> declaration, one <form> per form
of the notation, each with its <pattern> and optionally its <description>:

    <notation-key source="dataset" key="ds">
      <form>
        <pattern>ds:{table}</pattern>
        <description>row count, columns, foreign keys</description>
      </form>
      ...
    </notation-key>

The forms come from the SKILL.md front matter: under `metadata`, every entry whose key starts
with the notation key and a colon is a form, its value the description (a string, as the Agent
Skills spec requires of metadata values; a YAML `|` block keeps several lines).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

from .backend import Backend, NotFound

SKILL_MD = Path(__file__).resolve().parents[2] / 'SKILL.md'
DEFAULT_KEY = 'ds'
DEFAULT_SKILL_NAME = 'dataset'

SEGMENT = r'[A-Za-z_][A-Za-z0-9_]*'
PARAMETER = r'[0-9]+'   # a later segment may be a number
SQL = 'sql'
SQL_USAGE = ('ds:sql needs a SELECT in backticks straight after it, for example '
             "ds:sql`SELECT * FROM sales LIMIT 3`.")
OPENING = '`([{"\''
ESCAPE = '\\'   # straight before the key: a mention, not a use


# ── Front matter ─────────────────────────────────────────────────────────────

def front_matter_value(pattern: str, default: str, skill_md: Path = SKILL_MD) -> str:
    """First capture of `pattern` in SKILL.md front matter (no YAML dependency)."""
    try:
        text = skill_md.read_text()
    except OSError:
        return default
    front = re.match(r'---\n(.*?)\n---', text, re.S)
    found = front and re.search(pattern, front.group(1), re.M)
    return found.group(1) if found else default


def read_notation_key(skill_md: Path = SKILL_MD) -> str:
    return front_matter_value(r'^\s+notation-key:\s*["\']?([^\s"\']+)', DEFAULT_KEY, skill_md)


def read_skill_name(skill_md: Path = SKILL_MD) -> str:
    return front_matter_value(r'^name:\s*["\']?([^\s"\']+)', DEFAULT_SKILL_NAME, skill_md)


def unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] == '"':
        return json.loads(value)
    if len(value) >= 2 and value[0] == value[-1] == "'":
        return value[1:-1].replace("''", "'")
    return value


def read_forms(skill_md: Path = SKILL_MD, key: str | None = None) -> list[tuple[str, str]]:
    """(pattern, description) for each form under `metadata`, in file order.

    A form is a metadata entry whose (quoted) key starts with the notation key and a colon. The
    value is a quoted or plain string, or a `|` block of more-indented lines; '' when absent.
    """
    key = key or read_notation_key(skill_md)
    try:
        text = skill_md.read_text()
    except OSError:
        return []
    front = re.match(r'---\n(.*?)\n---', text, re.S)
    lines = front.group(1).splitlines() if front else []
    forms, in_metadata, i = [], False, 0
    entry = re.compile(r'^(\s+)("(?:[^"\\]|\\.)*"|\'(?:[^\']|\'\')*\'):\s*(.*)$')
    while i < len(lines):
        line = lines[i]
        i += 1
        if not line.startswith((' ', '\t')):
            in_metadata = line.rstrip() == 'metadata:'
            continue
        found = in_metadata and entry.match(line)
        if not found:
            continue
        indent, name, value = len(found.group(1)), unquote(found.group(2)), found.group(3).strip()
        if value in ('|', '|-'):
            block = []
            while i < len(lines) and (not lines[i].strip() or len(lines[i]) - len(lines[i].lstrip()) > indent):
                block.append(lines[i])
                i += 1
            margin = min((len(b) - len(b.lstrip()) for b in block if b.strip()), default=0)
            value = '\n'.join(b[margin:] for b in block).strip('\n')
        else:
            value = unquote(value)
        if name.startswith(key + ':'):
            forms.append((name, value))
    return forms


def build_declaration(skill: str, key: str, forms: list[tuple[str, str]], descriptions: bool = True) -> str:
    """The <notation-key> declaration of the key and its forms; '' when there are no forms. skill
    names the source of the notation (the source attribute)."""
    if not forms:
        return ''
    lines = [f'<notation-key source={quoteattr(skill)} key={quoteattr(key)}>']
    for pattern, description in forms:
        lines += ['  <form>', f'    <pattern>{escape(pattern)}</pattern>']
        if descriptions and description:
            text = escape(description).splitlines()
            if len(text) == 1:
                lines.append(f'    <description>{text[0]}</description>')
            else:
                lines += ['    <description>', *(f'      {t}' if t else '' for t in text), '    </description>']
        lines.append('  </form>')
    lines.append('</notation-key>')
    return '\n'.join(lines)


def declaration(descriptions: bool = True, skill_md: Path = SKILL_MD) -> str:
    key = read_notation_key(skill_md)
    return build_declaration(read_skill_name(skill_md), key, read_forms(skill_md, key), descriptions)


# ── Finding notations ────────────────────────────────────────────────────────

def notation_pattern(key: str) -> re.Pattern[str]:
    before = r'(?<!' + re.escape(ESCAPE) + r')(?<![^\s' + re.escape(OPENING) + r'])'
    after = r'(?![\w-])(?!:[\w-])'   # \w is Unicode: `ds:café` is not cut to `ds:caf`
    after += r'(?!`\{[A-Za-z_]\w*\}`)'   # ds:sql`{select}`: a documented form
    return re.compile(before + re.escape(key) + r'(:' + SEGMENT + r'(?::(?:' + SEGMENT + '|' + PARAMETER + r'))*)' + after)


def sql_pattern(key: str) -> re.Pattern[str]:
    """`ds:sql` and the backtick span straight after it; not when `ds:sql` itself follows a backtick."""
    before = r'(?<!' + re.escape(ESCAPE) + r')(?<![^\s' + re.escape(OPENING.replace('`', '')) + r'])'
    placeholder = r'(?!(?i:sql)`\{[A-Za-z_]\w*\}`)'   # ds:sql`{select}` documents the form; it is not a query
    return re.compile(before + re.escape(key) + r':' + placeholder + r'((?i:sql)`[^`\n]*`)')


def escaped_sql_pattern(key: str) -> re.Pattern[str]:
    """An escaped `\\ds:sql` and its span: a mention, so nothing inside the span is read either."""
    return re.compile(re.escape(ESCAPE + key) + r':(?i:sql)`[^`\n]*`')


def is_sql(payload: str) -> bool:
    return payload[:3].lower() == SQL and payload[3:4] in ('', '`', ':')


def find_notations(prompt: str, key: str | None = None) -> list[tuple[str, str]]:
    """(notation as typed, payload) for each notation, in order of first appearance, once each.

    A ds:sql notation's payload is `sql` and its backtick span as typed: sql`SELECT ...`.
    """
    key = key or read_notation_key()
    sql = [(m.start(), m.end(), m.group(0), m.group(1)) for m in sql_pattern(key).finditer(prompt)]
    spans = [(start, end) for start, end, _, _ in sql]
    spans += [(m.start(), m.end()) for m in escaped_sql_pattern(key).finditer(prompt)]
    inside = lambda pos: any(start <= pos < end for start, end in spans)  # noqa: E731
    plain = [(m.start(), m.end(), m.group(0), m.group(1)[1:])
             for m in notation_pattern(key).finditer(prompt) if not inside(m.start())]
    found: list[tuple[str, str]] = []
    for _start, _end, notation, payload in sorted(sql + plain):
        if notation not in (n for n, _ in found):
            found.append((notation, payload))
    return found


# ── Expanded forms ───────────────────────────────────────────────────────────

INSTRUCTIONS = ('off', 'link', 'role')


def instruction_text(notation: str, tag: str, wording: str = 'link') -> str:
    """The <instruction> line in one of its wordings: 'link' or 'role'."""
    if wording == 'role':
        if tag == 'expanded':
            return (f"This is the data {notation} in the user's message refers to, already looked up. "
                    'Your role is to evaluate it: answer from it. There is nothing more to fetch.')
        return (f"{notation} in the user's message was looked up and could not be resolved. Your role is to "
                'evaluate this: say so, and do not guess what it refers to. There is nothing more to fetch.')
    if tag == 'expanded':
        return f"This is what {notation} in the user's message refers to. Answer from it."
    return f"{notation} in the user's message could not be resolved. Say so; do not guess what it refers to."


def build_expanded_form(notation: str, tag: str, text: str, skill: str, instruction: str = 'off',
                        key: str = DEFAULT_KEY) -> str:
    """tag is 'expanded' or 'error'; skill names the source of the block (its source attribute), key its
    notation key; instruction is 'off', 'link' or 'role'. The notation goes in the ref attribute."""
    if instruction not in INSTRUCTIONS:
        raise ValueError(f'instruction must be one of {", ".join(INSTRUCTIONS)}, not {instruction!r}')
    lines = [f'<notation source={quoteattr(skill)} key={quoteattr(key)} ref={quoteattr(notation)}>']
    if instruction != 'off':
        lines.append(f'  <instruction>{escape(instruction_text(notation, tag, instruction))}</instruction>')
    lines.append(f'  <{tag}>')
    lines += [f'    {line}' for line in escape(text).splitlines()]
    lines += [f'  </{tag}>', '</notation>']
    return '\n'.join(lines)


def resolve(payload: str, backend: Backend | None) -> tuple[str, str]:
    """(tag, text) for a payload: ('expanded', ...) or ('error', ...)."""
    if backend is None:
        return 'error', 'No dataset is configured; set DATASET_SKILL_DB to a SQLite file.'
    try:
        if is_sql(payload):
            if payload[3:4] != '`':
                raise NotFound(SQL_USAGE)
            return 'expanded', backend.query(payload[4:-1])
        return 'expanded', backend.expand(payload)
    except NotFound as e:
        return 'error', e.text()


def expand_prompt(prompt: str, backend: Backend | None, *, instruction: str = 'off',
                  key: str | None = None, skill: str | None = None) -> str:
    """Expanded forms for every notation in the prompt, joined by newlines, or '' if none."""
    skill = skill or read_skill_name()
    key = key or read_notation_key()
    forms = []
    for notation, payload in find_notations(prompt, key):
        tag, text = resolve(payload, backend)
        forms.append(build_expanded_form(notation, tag, text, skill, instruction, key))
    return '\n'.join(forms)
