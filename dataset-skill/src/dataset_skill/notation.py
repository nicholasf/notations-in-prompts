"""Finding ds notations in a prompt and building their expanded forms.

A notation is the key (`ds`, from SKILL.md front matter) followed by one or more `:identifier`
segments, where an identifier is [A-Za-z_][A-Za-z0-9_]*:

    ds:sales   ds:sales:schema   ds:sales:sample

It starts at the start of the prompt, after whitespace, or after an opening delimiter
(` ( [ { " '), so `ids:x` is not one but `ds:x` in backticks is. It ends at the first
character that cannot continue an identifier, so closing backticks and sentence punctuation
are never part of it. Every segment is captured (`ds:a:b:c` is resolved, and fails, as typed
rather than being cut short). A hyphen or a non-ASCII letter straight after a segment, or a
colon followed by a digit, letter or hyphen that cannot start a segment, means it is not a
notation. A bare `ds` is not one.

`ds:sql` is the one notation with a parameter: a SELECT in backticks straight after it,

    ds:sql`SELECT shop, amount FROM sales WHERE shop = 'AAA'`

The span runs to the next backtick on the same line, so the SQL cannot contain a backtick
(quote identifiers with double quotes). Nothing inside the span is read as another notation.
When `ds:sql` itself follows a backtick (`` `ds:sql` ``, a mention in inline code), the next
backtick closes that code and is not a parameter. `ds:sql` without a span, or `ds:sql:x`,
resolves to an error that says how to write it. `sql` is reserved: it never names a table.

Each notation's expanded form is added after the prompt, in the same format as the topology
skill's, so results transfer between them:

    <skill-notation skill="dataset">
      <notation>ds:sales</notation>
      <expanded>
        Table sales: 7 rows.
        ...
      </expanded>
    </skill-notation>

An unresolvable notation gets <error> in place of <expanded>. With `instruction=True` an
<instruction> element, telling the model how the block relates to the notation, comes before
<expanded> or <error>; this is an eval variant, off by default.
"""

from __future__ import annotations

import re
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

from .backend import Backend, NotFound

SKILL_MD = Path(__file__).resolve().parents[2] / 'SKILL.md'
DEFAULT_KEY = 'ds'
DEFAULT_SKILL_NAME = 'dataset'

SEGMENT = r'[A-Za-z_][A-Za-z0-9_]*'
SQL = 'sql'
SQL_USAGE = ('ds:sql needs a SELECT in backticks straight after it, for example '
             "ds:sql`SELECT * FROM sales LIMIT 3`.")
OPENING = '`([{"\''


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


# ── Finding notations ────────────────────────────────────────────────────────

def notation_pattern(key: str) -> re.Pattern[str]:
    before = r'(?<![^\s' + re.escape(OPENING) + r'])'
    after = r'(?![\w-])(?!:[\w-])'   # \w is Unicode: `ds:café` is not cut to `ds:caf`
    return re.compile(before + re.escape(key) + r'((?::' + SEGMENT + r')+)' + after)


def sql_pattern(key: str) -> re.Pattern[str]:
    """`ds:sql` and the backtick span straight after it; not when `ds:sql` itself follows a backtick."""
    before = r'(?<![^\s' + re.escape(OPENING.replace('`', '')) + r'])'
    return re.compile(before + re.escape(key) + r':((?i:sql)`[^`\n]*`)')


def is_sql(payload: str) -> bool:
    return payload[:3].lower() == SQL and payload[3:4] in ('', '`', ':')


def find_notations(prompt: str, key: str | None = None) -> list[tuple[str, str]]:
    """(notation as typed, payload) for each notation, in order of first appearance, once each.

    A ds:sql notation's payload is `sql` and its backtick span as typed: sql`SELECT ...`.
    """
    key = key or read_notation_key()
    sql = [(m.start(), m.end(), m.group(0), m.group(1)) for m in sql_pattern(key).finditer(prompt)]
    inside = lambda pos: any(start <= pos < end for start, end, _, _ in sql)  # noqa: E731
    plain = [(m.start(), m.end(), m.group(0), m.group(1)[1:])
             for m in notation_pattern(key).finditer(prompt) if not inside(m.start())]
    found: list[tuple[str, str]] = []
    for _start, _end, notation, payload in sorted(sql + plain):
        if notation not in (n for n, _ in found):
            found.append((notation, payload))
    return found


# ── Expanded forms ───────────────────────────────────────────────────────────

def instruction_text(notation: str, tag: str) -> str:
    if tag == 'expanded':
        return f"This is what {notation} in the user's message refers to. Answer from it."
    return f"{notation} in the user's message could not be resolved. Say so; do not guess what it refers to."


def build_expanded_form(notation: str, tag: str, text: str, skill: str, instruction: bool = False) -> str:
    """tag is 'expanded' or 'error'; skill names the skill that produced the block."""
    lines = [f'<skill-notation skill={quoteattr(skill)}>',
             f'  <notation>{escape(notation)}</notation>']
    if instruction:
        lines.append(f'  <instruction>{escape(instruction_text(notation, tag))}</instruction>')
    lines.append(f'  <{tag}>')
    lines += [f'    {line}' for line in escape(text).splitlines()]
    lines += [f'  </{tag}>', '</skill-notation>']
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


def expand_prompt(prompt: str, backend: Backend | None, *, instruction: bool = False,
                  key: str | None = None, skill: str | None = None) -> str:
    """Expanded forms for every notation in the prompt, joined by newlines, or '' if none."""
    skill = skill or read_skill_name()
    forms = []
    for notation, payload in find_notations(prompt, key):
        tag, text = resolve(payload, backend)
        forms.append(build_expanded_form(notation, tag, text, skill, instruction))
    return '\n'.join(forms)
