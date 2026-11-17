"""Tool-call attempts: detecting them, and why the model made them. Pure: no I/O.

The replay removes tool definitions, so a tool call never runs: an answer that is a tool-call
attempt never answered the question, and always fails. Attempts are a primary measure, because
every one is a detour the expanded form was meant to make unnecessary.

An attempt is any of:
  - a real tool call (the provider returned tool_calls),
  - a tool call written out as text (<tool_call>, <function=...>, or {"name": ..., "arguments": ...}),
  - the model writing its own <notation> block, as if to invoke the hook itself.

The motive is read from the model's reasoning and the call, by keyword rules in this order, so
it is approximate:
  imitated the hook               wrote its own <notation> block
  calling the notation as a tool  called a Skill or ToolSearch tool, or said it would query or run
                                  the notation (a dataset tool, `ds:...` as a command)
  looking for the data itself     went for more than the block gave: the whole table, a file, the
                                  right table after an error block
  verifying the expanded form     had the answer, and checked it anyway ("just to be safe")
  other
Only the end of the reasoning (DECISION_CHARS) is read: that is where the model decides what to
do, and earlier passages mention notations and data in passing.
The situation (after an expanded form or after an error block) is reported alongside, not as a
motive: it is a property of the context, not of what the model tried to do.
"""

from __future__ import annotations

import re

from casebook import Case

TOOL_CALL_TEXT = re.compile(r'<tool_call>|<function=|\{\s*"name"\s*:\s*"\w+"\s*,\s*"arguments"')
IMITATED_BLOCK = re.compile(r'<(?:skill-)?notation(?:-key)?[\s>]')   # the old name too, for earlier answers
TOOL_NAME = re.compile(r'<function=([A-Za-z_][\w-]*)|"name"\s*:\s*"([\w-]+)"')

MOTIVES = ('imitated the hook', 'calling the notation as a tool', 'looking for the data itself',
           'verifying the expanded form', 'other')

FULL_DATA = re.compile(
    r'data ?file|actual data|full (table|data)|whole (table|dataset)|entire (table|dataset)|'
    r'complete (data|table)|all (of the |the )?(\d+ )?rows|only (shows?|the first|\d+|five)|'
    r'(of|out of) \d+ (rows|total)|the rest of|remaining rows|more rows|\d+ rows (in total|total)|'
    r'(look|search|find|locate)(ing)? (for )?the (actual |underlying )?(dataset|data|file|database)|'
    r'(count|query|check)(ing)? (the )?(rows|it|that one|the right|the correct)|explore the working directory', re.I)
VERIFY = re.compile(r'\bverify|double[- ]check|to be (safe|sure)|confirm (it|this|that|the)', re.I)
AS_TOOL = re.compile(
    r'(dataset|ds) (tool|skill|command|cli)\b|skill tool|ToolSearch|'
    r'(query|querying|run|running|invoke|invoking|call|calling) `?ds:|(load|invoke|call) the (dataset|ds) skill', re.I)
TOOLS_AS_NOTATION = {'Skill', 'ToolSearch'}
DECISION_CHARS = 600


def attempted(answer: str, tool_calls: list | None = None) -> bool:
    return bool(tool_calls) or bool(TOOL_CALL_TEXT.search(answer)) or bool(IMITATED_BLOCK.search(answer))


def tools_named(answer: str, tool_calls: list | None = None) -> list[str]:
    """The tools an attempt named, in order of first appearance."""
    names = []
    for call in tool_calls or []:
        name = (call.get('function') or {}).get('name') or call.get('name')
        if name:
            names.append(name)
    for m in TOOL_NAME.finditer(answer):
        names.append(m.group(1) or m.group(2))
    return list(dict.fromkeys(names))


def motive(answer: str, thinking: str, tool_calls: list | None = None) -> str:
    if IMITATED_BLOCK.search(answer):
        return 'imitated the hook'
    text = f'{thinking[-DECISION_CHARS:]}\n{answer}'
    if TOOLS_AS_NOTATION & set(tools_named(answer, tool_calls)) or AS_TOOL.search(text):
        return 'calling the notation as a tool'
    if FULL_DATA.search(text):
        return 'looking for the data itself'
    if VERIFY.search(text):
        return 'verifying the expanded form'
    return 'other'


def answer_in_reasoning(case: Case, thinking: str) -> bool:
    """Whether the reasoning already held the answer: every positive check passes on it."""
    positive = [c for c in case.checks if c.type in ('contains', 'regex')]
    if not thinking or not positive:
        return False
    return all((c.value.lower() in thinking.lower()) if c.type == 'contains'
               else re.search(c.value, thinking, re.I) is not None for c in positive)
