"""Scoring an answer against a case's checks. Pure: no I/O."""

from __future__ import annotations

import re
from dataclasses import dataclass

from casebook import Case, Check

TOOL_CALL_FAILURE = 'tool-call attempt (tools are removed, so the model never answered)'


@dataclass(frozen=True)
class Score:
    passed: bool
    failed: tuple[str, ...]   # a description of each failed check; empty when passed


def check_passes(check: Check, answer: str) -> bool:
    if check.type == 'contains':
        return check.value.lower() in answer.lower()
    if check.type == 'not_contains':
        return check.value.lower() not in answer.lower()
    found = re.search(check.value, answer, re.I) is not None
    return found if check.type == 'regex' else not found


def score(case: Case, answer: str, tool_call: bool = False) -> Score:
    """A tool-call attempt always fails, whatever its text happens to contain."""
    failed = ((TOOL_CALL_FAILURE,) if tool_call else ()) + tuple(
        c.describe() for c in case.checks if not check_passes(c, answer))
    return Score(not failed, failed)
