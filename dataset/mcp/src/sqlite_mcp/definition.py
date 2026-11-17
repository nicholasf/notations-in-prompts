"""The server's tool: its name, its description and its parameters, and the server's instructions.

This is all the model is told. There is no skill and no declaration: the description carries the
notation's forms, what each returns, and when to call the tool. It is the MCP pattern's
equivalent of a skill's SKILL.md. The server derives the parameters' schema from the tool
function's signature; PARAMETERS is what that schema is expected to be, and a test checks it.
"""

from __future__ import annotations

SERVER = 'sqlite'
NAME = 'sqlite_resolve'
KEY = 'ds'

FORMS = (
    ('ds:{table}', 'row count, columns, foreign keys'),
    ('ds:{table}:schema', "each column's type, nullability and primary key, and its comment from the CREATE TABLE"),
    ('ds:{table}:first', 'the first 5 rows, in table order'),
    ('ds:{table}:first:{n}', 'the first n rows, in table order (n from 1 to 20)'),
    ('ds:sql`{select}`', 'the query as run, and the rows it returns (at most 20)'),
)

DESCRIPTION = '\n'.join([
    "Resolve a ds notation in the user's message against the SQLite database, and return what it "
    'refers to. A notation is `ds:` followed by a form:',
    *(f'- {pattern}: {meaning}' for pattern, meaning in FORMS),
    f'Call {NAME} once for each notation the user wrote, passing it exactly as written, and answer '
    'from what it returns. Do not call it for a notation escaped with a backslash (\\ds:...): that is '
    'a mention of the notation, not a use. If the result is an error, say so and do not guess what '
    'the notation refers to.',
])

PARAMETERS = {
    'type': 'object',
    'properties': {
        'notation': {
            'type': 'string',
            'description': 'One notation exactly as the user wrote it, e.g. ds:{table}:first:{n}.',
        },
    },
    'required': ['notation'],
    'additionalProperties': False,
}


INSTRUCTIONS = (f'Resolves ds notations in the user\'s message against a SQLite database: call {NAME} '
                'once for each notation the user wrote.')


def definition() -> dict:
    """The definition as a harness declares a tool: name, description, JSON Schema parameters."""
    return {'name': NAME, 'description': DESCRIPTION, 'parameters': PARAMETERS}
