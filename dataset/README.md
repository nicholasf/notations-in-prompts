# dataset

Generic ways of giving a model a dataset, which here happens to be a SQLite database: the `ds`
notation implemented as separate patterns, each complete on its own. They differ in how a notation in the user's message becomes its expanded form in the
context:

| Pattern | Who resolves the notation | What the model is told | Where |
|---|---|---|---|
| skill | the harness, by calling the skill on the message, before the model runs | a declaration of the forms at session start; each expanded form in a block | `skill/` |
| tool | the model, by calling `sqlite_resolve` | the tool's description | `tool/` |
| MCP | the model, by calling the MCP server's `sqlite_resolve` | the tool's description and the server's instructions | `mcp/` |
| RAG (the contrast) | no notation: the harness embeds the whole message and retrieves the most similar chunks of the database | the retrieved chunks, in a block on each message | `rag/` |

No code is shared between patterns, by design. Each resolves the same notation to the same
expanded form (`eval/tests/test_pattern_parity.py` checks it), so comparing them measures how the
expanded form reaches the model, not what it says. RAG has no notation and no expanded form: it is
the contrast, an approximate search where the others make an exact reference.
