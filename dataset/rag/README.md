# sqlite RAG

The **RAG pattern** (retrieval-augmented generation), the contrast to the notation patterns. It
has no notation. On each message the user's whole text is used as a search query against the
database turned into text, and the closest pieces of text are put in the context before the
model answers.

```
user:       What is the largest amount in ds:sales:first:3?
retrieved:  the 5 chunks whose meaning is closest to the message: perhaps the sales table's
            description and four rows, but not necessarily the first three
model:      answers from whatever was retrieved
```

The skill pattern delivers the same way: the harness adds text to the context before the model
runs. What differs is how that text is chosen. A notation is an **exact reference**:
`ds:sales:first:3` names exactly the first three rows. RAG is a **similarity search**: it returns
what reads most like the question, which may or may not be what the question needs.

This is classic RAG: retrieval runs on every message, automatically, and the message is the
query, notation and all. RAG does not parse `ds:…`; to it the notation is only more text.

## How it works

Two stages: indexing, once, ahead of time; and retrieval, on every message.

### 1. Indexing (once)

1. **Chunking** (`chunks.py`): the database becomes short texts, called chunks.
   - One per table: its name, row count, columns (type, NOT NULL, primary key and the comment
     from the CREATE TABLE) and foreign keys:
     `Table sales (7 rows). Columns: id (INTEGER, primary key); shop (TEXT, NOT NULL); amount (INTEGER, NOT NULL): in cents; … Foreign keys: shop references shops(code).`
   - One per row, in table order, naming each column:
     `sales row 3: id 3, shop AAA, amount 900, note refund`.

   Views are left out: they hold no rows of their own.
2. **Embedding** (`embed.py`): each chunk goes to an embedding model, which returns a vector: a
   list of 768 numbers placed so that texts with similar meaning point in similar directions.
3. **Storing** (`index.py`): every chunk's text and vector goes into one JSON file, the index.

### 2. Retrieval (each message)

1. Embed the user's message with the same model (`retrieve.py`).
2. Score every chunk by **cosine similarity** between its vector and the message's: 1 means
   they point the same way, 0 that they are unrelated.
3. Take the top k chunks (k = 5, `SQLITE_RAG_TOP_K`).
4. Add them to the context before the model runs, most similar first, with their scores:

```
<retrieved-context>
Passages retrieved from the database for the user's message, most similar first:

[1] (similarity 0.812)
Table sales (7 rows). Columns: …

[2] (similarity 0.774)
sales row 3: id 3, shop AAA, amount 900, note refund
…
</retrieved-context>
```

The block says what it is and nothing more: no instruction to the model, as in a plain RAG setup.

## The embedding model

[`nomic-embed-text`](https://ollama.com/library/nomic-embed-text): Nomic AI, open weights,
Apache 2.0, 137M parameters, 768 dimensions, about 270 MB. Served by Ollama, whose build reads
up to 2,048 tokens per text:

```
ollama pull nomic-embed-text
```

- It needs a **task prefix**: `search_document: ` before each chunk, `search_query: ` before
  the message. Without them, retrieval quietly gets worse. `embed.py` adds them.
- The model's digest is written into the index. A query is refused if the server's model has a
  different digest, because vectors from different models are not comparable.
- Another Ollama embedding model can be used with `SQLITE_RAG_MODEL` when indexing; queries use
  whatever model the index names.

## The index

Plain JSON, so it can be read, diffed and visualised. One chunk per line, so a diff shows which
chunks changed:

```
{
  "model": "nomic-embed-text",
  "digest": "…",
  "dimensions": 768,
  "database": "synthetic.sqlite",
  "chunks": [
    {"id":"table:sales","kind":"table","table":"sales","text":"Table sales (7 rows). …","vector":[0.012345,-0.045678,…]},
    {"id":"row:sales:1","kind":"row","table":"sales","text":"sales row 1: …","vector":[…]}
  ]
}
```

Vectors are rounded to 6 decimal places: that roughly halves the file and does not change which
chunks come out on top. An index belongs with its database, not with this pattern.

### Is JSON slower?

Not at this size. A database of about 120 rows makes about 120 vectors of 768 numbers: a file of
under 1 MB that loads in a few tens of milliseconds. Comparing a query against every chunk in
plain Python takes a few milliseconds more. Embedding the query takes tens of milliseconds once
the model is loaded, and the model's answer takes seconds, so the store is never the slow part.

JSON starts to cost at tens of thousands of chunks:
- the file grows to hundreds of megabytes, since each number is written as text (about 9
  characters, rounded) instead of 4 bytes;
- the whole file is parsed on every message;
- every query is compared against every vector.

At that scale you would use a binary array (NumPy's `.npy`) or a vector index (sqlite-vec,
FAISS), which compares a query only against nearby vectors.

## What to expect against the notation patterns

The same questions as the notation patterns, with the notation left in the message as text:
- **Likely to do well**: questions about a table's columns or how two tables join, where a table
  chunk holds the answer and its words match the question's.
- **Likely to fail**: questions needing exact, ordered or complete data: the first n rows, a sum
  or count over many rows, a value for one row among many similar ones. Rows of numbers embed
  very alike (their scores differ in the second decimal place), so which rows come back is close
  to arbitrary. Similar is not the same as exact.
- **Errors**: there is no notation to fail. A misspelt table simply retrieves the closest real
  one, and the model is never told that anything was wrong.

## Using it

```
export SQLITE_RAG_OLLAMA={ollama}          # e.g. http://localhost:11434
python -m sqlite_rag index {database} {index.json}
export SQLITE_RAG_INDEX={index.json}
python -m sqlite_rag retrieve "{message}"   # the block the hook would add
```

(with `PYTHONPATH=src`). Then point a harness at it:

- **pi**: symlink `harnesses/pi/sqlite-rag.ts` into pi's extensions directory, with
  `SQLITE_RAG_INDEX` and `SQLITE_RAG_OLLAMA` set where pi runs.
- **Claude Code**: add the `UserPromptSubmit` hook from
  `harnesses/claude-code/settings.example.json` to your settings, with your paths.

If retrieval fails (no index, the server unreachable, a different model), nothing is added, the
reason goes to stderr, and the message still reaches the model.

## Layout

```
harnesses/pi/sqlite-rag.ts                   adds the retrieved block on each message
harnesses/claude-code/settings.example.json  the same, as a UserPromptSubmit hook
src/sqlite_rag/
  chunks.py                                  the database as chunks
  embed.py                                   Ollama's /api/embed, with the task prefixes
  index.py                                   builds, writes and reads the index (JSON)
  retrieve.py                                cosine similarity, top k, the block
  hook.py                                    what a harness calls on each message
  __main__.py                                python -m sqlite_rag index | retrieve | hook
tests/                                       a synthetic database and a fake embedding server
```

Nothing here is shared with the other patterns: this pattern has its own code. No dependencies
beyond the Python standard library: the store is JSON and the similarity is a short loop.

Later: a small script that projects the vectors to 2D, to show which chunks sit near each other
and where a question lands among them.
