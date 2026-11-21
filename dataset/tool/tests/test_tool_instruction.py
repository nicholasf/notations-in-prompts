"""The optional instruction line at the start of a result (SQLITE_TOOL_INSTRUCTION=role)."""

import pytest

from sqlite_tool.resolve import resolve


def test_off_adds_nothing(db):
    assert resolve('ds:sales', db, 'off') == resolve('ds:sales', db)


def test_role_starts_an_expanded_result_with_the_line(db):
    result = resolve('ds:sales', db, 'role')
    assert result.ok and result.text.startswith(
        "This is the data ds:sales in the user's message refers to, already looked up. Your role is to "
        'evaluate it: answer from it. There is nothing more to fetch.\n\n')
    assert result.text.endswith(resolve('ds:sales', db).text)


def test_role_starts_an_error_with_the_line_and_keeps_the_reason(db):
    result = resolve('ds:sale', db, 'role')
    assert not result.ok and result.text.startswith(
        "ds:sale in the user's message was looked up and could not be resolved. Your role is to "
        'evaluate this: say so, and do not guess what it refers to.')
    assert 'Did you mean: ds:sales' in result.text


def test_an_unknown_wording_is_refused(db):
    with pytest.raises(ValueError):
        resolve('ds:sales', db, 'link')
