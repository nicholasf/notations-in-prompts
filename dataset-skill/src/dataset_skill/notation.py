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


def find_notations(prompt: str, key: str | None = None) -> list[tuple[str, str]]:
    """(notation as typed, payload) for each notation, in order of first appearance, once each."""
    key = key or read_notation_key()
    found: list[tuple[str, str]] = []
    for match in notation_pattern(key).finditer(prompt):
        notation = match.group(0)
        if notation not in (n for n, _ in found):
            found.append((notation, match.group(1)[1:]))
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
