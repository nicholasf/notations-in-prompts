"""The server as an MCP client sees it: in-process, and over stdio as a harness runs it."""

import asyncio
import os
import sys
from pathlib import Path

import pytest

mcp = pytest.importorskip('mcp')   # the pinned SDK: run these with dataset/mcp/.venv

from mcp import Client, StdioServerParameters  # noqa: E402

from sqlite_mcp.definition import DESCRIPTION, INSTRUCTIONS, NAME, PARAMETERS, SERVER  # noqa: E402

SRC = Path(__file__).resolve().parents[1] / 'src'


def run(coroutine):
    return asyncio.run(coroutine)


async def session(target, calls):
    async with Client(target) as client:
        tools = (await client.list_tools()).tools
        results = [await client.call_tool(NAME, {'notation': n}) for n in calls]
        return client, tools, results


@pytest.fixture
def server(db, monkeypatch):
    monkeypatch.setenv('SQLITE_MCP_DB', str(db))
    from sqlite_mcp.server import server
    return server


def test_one_tool_with_the_definition(server):
    _, tools, _ = run(session(server, []))
    assert [t.name for t in tools] == [NAME]
    tool = tools[0]
    assert tool.description == DESCRIPTION
    assert tool.input_schema['required'] == PARAMETERS['required']
    assert tool.input_schema['properties']['notation']['type'] == 'string'
    assert tool.input_schema['properties']['notation']['description'] == \
        PARAMETERS['properties']['notation']['description']
    assert server.name == SERVER and server.instructions == INSTRUCTIONS


def test_results_and_errors(server):
    _, _, (ok, bad) = run(session(server, ['ds:sales:first:2', 'ds:sale']))
    assert not ok.is_error and ok.content[0].text.startswith('First 2 rows of table sales')
    assert bad.is_error and bad.content[0].text.startswith('ds:sale could not be resolved.')


def test_over_stdio(db):
    params = StdioServerParameters(command=sys.executable, args=['-m', 'sqlite_mcp'],
                                   env={**os.environ, 'PYTHONPATH': str(SRC), 'SQLITE_MCP_DB': str(db)})
    _, tools, (ok,) = run(session(params, ['ds:sales']))
    assert [t.name for t in tools] == [NAME]
    assert ok.content[0].text.startswith('Table sales: 7 rows.')
