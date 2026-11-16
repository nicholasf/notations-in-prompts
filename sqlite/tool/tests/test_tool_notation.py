"""Reading the one notation the model passes."""

import pytest

from sqlite_tool.notation import payload
from sqlite_tool.sqlite_backend import NotFound


@pytest.mark.parametrize('notation, expected', [
    ('ds:sales', 'sales'),
    ('ds:sales:schema', 'sales:schema'),
    ('ds:sales:first', 'sales:first'),
    ('ds:sales:first:3', 'sales:first:3'),
    ('  ds:sales  ', 'sales'),
    ('`ds:sales:first`', 'sales:first'),
    ('ds:sql`SELECT 1`', 'sql`SELECT 1`'),
    ('ds:SQL`SELECT 1`', 'SQL`SELECT 1`'),
    ('`ds:sql`SELECT 1``', 'sql`SELECT 1`'),
    ('`ds:sql`SELECT 1`', 'sql`SELECT 1`'),
    ('ds:sqlish', 'sqlish'),
    ('ds:sales:bogus:x', 'sales:bogus:x'),   # a notation in form; the resolver says what is wrong
])
def test_notations_give_their_payload(notation, expected):
    assert payload(notation) == expected


@pytest.mark.parametrize('notation, reason', [
    ('\\ds:sales', 'escaped with a backslash'),
    ('ds:{table}', 'placeholder'),
    ('ds:{table}:first:{n}', 'placeholder'),
    ('ds:sql', 'SELECT in backticks'),
    ('ds:sql:x', 'SELECT in backticks'),
    ('sales', 'not a ds notation'),
    ('ds:9', 'not a ds notation'),
    ('ds:sales first', 'not a ds notation'),
    ('ds:sales, ds:shops', 'not a ds notation'),
    ('', 'not a ds notation'),
])
def test_anything_else_is_refused_with_a_reason(notation, reason):
    with pytest.raises(NotFound, match=reason):
        payload(notation)
