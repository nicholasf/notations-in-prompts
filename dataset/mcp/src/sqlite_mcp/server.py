"""The MCP server: one tool, sqlite_resolve, over stdio.

Built on the official MCP Python SDK (`mcp`, pinned in pyproject.toml), whose MCPServer handles
the protocol: the handshake, listing the tool with a JSON Schema derived from the function's
signature, and calls. A notation that cannot be resolved is returned as an error result
(isError), with the reason and suggestions as its text and nothing added: the tool builds the
result itself, since an exception would come back prefixed `Error executing tool ...`.

The database is SQLITE_MCP_DB, read on each call; SQLITE_MCP_INSTRUCTION=role starts each result's
text with an instruction line (resolve.py).
"""

from __future__ import annotations

import os
from typing import Annotated

from mcp.server.mcpserver import MCPServer
from mcp.types import CallToolResult, TextContent
from pydantic import Field

from .definition import DESCRIPTION, INSTRUCTIONS, NAME, PARAMETERS, SERVER
from .resolve import DB_VARIABLE, INSTRUCTION_VARIABLE, resolve

server = MCPServer(name=SERVER, instructions=INSTRUCTIONS)

NOTATION = PARAMETERS['properties']['notation']['description']


@server.tool(name=NAME, description=DESCRIPTION, structured_output=False)
def sqlite_resolve(notation: Annotated[str, Field(description=NOTATION)]) -> CallToolResult:
    result = resolve(notation, os.environ.get(DB_VARIABLE), os.environ.get(INSTRUCTION_VARIABLE) or 'off')
    return CallToolResult(content=[TextContent(type='text', text=result.text)], is_error=not result.ok)


def main() -> None:
    server.run('stdio')
