# sqlite MCP

The **MCP pattern** for the `ds` notation: an MCP server, `sqlite`, with one tool,
`sqlite_resolve`, that the model calls to resolve a notation it finds in the user's message.
There is no skill and nothing is added to the context. The tool's description is all the model
is told about the notation, as in the tool pattern; the difference is how the tool reaches the
harness: any harness that speaks MCP can load the server, with no harness-specific code.

```
user:       What is the largest amount in ds:sales:first:3?
model:      mcp__sqlite__sqlite_resolve({"notation": "ds:sales:first:3"})
tool:       First 3 rows of table sales (of 7): ...
model:      The largest amount is 900, in row 3.
```

Harnesses name the tool `mcp__sqlite__sqlite_resolve` (server, then tool).

## The tool

| | |
|---|---|
| name | `sqlite_resolve` |
| parameters | `notation`: one notation exactly as the user wrote it |
| returns | the expanded form, or why the notation could not be resolved (an error result, `isError`), with suggestions written as notations |

The description lists the forms (`ds:{table}`, `ds:{table}:schema`, `ds:{table}:first`,
`ds:{table}:first:{n}`, ``ds:sql`{select}` ``), what each returns, and says to call the tool
once per notation, passing it exactly, and not for a notation escaped with a backslash. The
server's instructions say the same in a line. Both are in `src/sqlite_mcp/definition.py`.

## Layout

```
harnesses/pi/mcp.example.json            pi: "exposure": "direct"
harnesses/claude-code/mcp.example.json   Claude Code
src/sqlite_mcp/
  definition.py                          the tool's name, description and parameters; the instructions
  notation.py                            checks the one notation passed and gives its payload
  sqlite_backend.py                      resolves a payload against the SQLite file, read-only
  resolve.py                             what a call returns: Result(ok, text)
  server.py                              the server (MCP Python SDK), one tool, stdio
  __main__.py                            python -m sqlite_mcp
tests/
pyproject.toml                           mcp==2.3.0, the only dependency of any pattern
```

Nothing here is shared with the skill or the tool pattern: each pattern has its own code.

## Installing

Make a virtual environment with the pinned SDK:

```
uv venv .venv && uv pip install --python .venv/bin/python -e '.[dev]'
```

(or `pip install mcp==2.3.0 pytest` into any venv), then point a harness at it, with
`SQLITE_MCP_DB` set to the SQLite file:

- **pi**: copy `harnesses/pi/mcp.example.json` into `~/.pi/agent/mcp.json` (or a trusted
  project's `.pi/mcp.json`), with your paths. Keep `"exposure": "direct"`: by default pi does not
  declare an MCP server's tools to the model, only to codemode scripts.
- **Claude Code**: `claude --mcp-config harnesses/claude-code/mcp.example.json` (with your paths),
  or add the entry to the project's `.mcp.json`.

## pi and Claude Code: what differs

The server, the tool's definition and what a call returns are the same in both: MCP makes them
independent of the harness. What differs is how each harness presents MCP to the model, as seen
in the requests each harness sends (recorded for the eval):

| | pi | Claude Code |
|---|---|---|
| tool declared to the model by default | no: only to codemode scripts; `"exposure": "direct"` declares it | no: deferred behind its ToolSearch tool; `ENABLE_TOOL_SEARCH=false` declares it |
| the tool's name | `mcp__sqlite__sqlite_resolve` | `mcp__sqlite__sqlite_resolve` |
| the server's instructions | not shown to the model | in the system prompt, under "MCP Server Instructions" |
| other MCP tools added | `list_mcp_resources`, `list_mcp_resource_templates`, `read_mcp_resource` | none |
| what surrounds it | pi's short system prompt and 4 tools of its own | Claude Code's long system prompt and its own tools |

The eval keeps only the pattern's tool on replay, so the extra tools do not reach the model
there; the system prompts and the server's instructions do.

Tests: `.venv/bin/python -m pytest` (the server tests need the SDK; the rest also run from the
repository's root suite).
