"""Reading the one notation the model passes to the tool.

The model finds the notation in the user's message and passes it to the server's tool, so this
only checks that it is one, and returns its payload (what follows `ds:`):

    ds:sales             ->  sales
    ds:sales:first:10    ->  sales:first:10
    ds:sql`SELECT 1`     ->  sql`SELECT 1`

A notation is the key, then an identifier segment ([A-Za-z_][A-Za-z0-9_]*), then any number of
segments that are identifiers or numbers (a number is a parameter, such as a count). `ds:sql`
takes a SELECT in backticks straight after it instead. Surrounding whitespace is ignored, and so
are backticks around the whole notation (`ds:sales`), as a model may copy them from the message.

Not notations, each refused with a reason the model can act on: one escaped with a backslash
(`\\ds:sales`, a mention), a form with a brace placeholder (`ds:{table}`), and anything else that
does not match.
"""

from __future__ import annotations

import re

from .definition import KEY
from .sqlite_backend import NotFound

SEGMENT = r'[A-Za-z_][A-Za-z0-9_]*'
PARAMETER = r'[0-9]+'
PLAIN = re.compile(re.escape(KEY) + r':(' + SEGMENT + r'(?::(?:' + SEGMENT + '|' + PARAMETER + r'))*)\Z')
SQL = re.compile(re.escape(KEY) + r':((?i:sql)`[^`\n]*`)\Z')
SQL_USAGE = ('ds:sql needs a SELECT in backticks straight after it, for example '
             "ds:sql`SELECT * FROM sales LIMIT 3`.")


def unwrap(text: str) -> str:
    """The notation without surrounding whitespace, or backticks around the whole of it."""
    text = text.strip()
    if text[:1] == '`' and SQL.match(text[1:]):   # `ds:sql`SELECT ...` : the opening backtick only
        return text[1:]
    if len(text) > 2 and text[0] == text[-1] == '`' and text[1:].startswith(KEY + ':'):
        inner = text[1:-1].strip()
        if PLAIN.match(inner) or SQL.match(inner):
            return inner
    return text


def payload(notation: str) -> str:
    """What follows `ds:` in a notation. Raises NotFound, with a reason, for anything else."""
    text = unwrap(notation)
    if text.startswith('\\' + KEY + ':'):
        raise NotFound(f'{text} is escaped with a backslash: a mention of the notation, not a use, '
                       'so there is nothing to resolve.')
    if text.startswith(KEY + ':') and '{' in text and '}' in text and not SQL.match(text):
        raise NotFound(f'{text} is a form with a placeholder, not a notation: put a name in place of '
                       'the braces.')
    found = SQL.match(text)
    if found:
        return found.group(1)
    if re.match(re.escape(KEY) + r':(?i:sql)(?![A-Za-z0-9_])', text):   # sql is never a table
        raise NotFound(SQL_USAGE)
    found = PLAIN.match(text)
    if found:
        return found.group(1)
    raise NotFound(f"'{text}' is not a ds notation: a notation is ds: followed by a table name, "
                   'and optionally :schema, :first or :first:{n}, or ds:sql with a SELECT in backticks.')
