# skill-notation-example

A working example of a *skill notation*, and a record of whether LLMs actually use it.

A notation is a short reference typed into a prompt, such as `ds:observations`. A prompt
hook finds it, resolves it, and adds its expanded form to the context after the prompt:

```xml
<notation source="dataset" key="ds" ref="ds:observations">
  <expanded>Table observations: ... rows. Columns: ...</expanded>
</notation>
```

The hook is deterministic and can be tested as usual. Whether a model relates the expanded
form to the notation is a behaviour, not a contract, so this repository measures it:
recorded contexts are replayed against pinned models and the scores are kept.

## The example skill

`dataset/skill/` resolves notations against any SQLite file:

| Notation | Expands to |
|---|---|
| `ds:{table}` | row count, columns, foreign keys |
| `ds:{table}:schema` | column types, nullability, primary key, and comments from the `CREATE TABLE` |
| `ds:{table}:first` | the first 5 rows, in table order |
| `ds:{table}:first:{n}` | the first n rows (a count from 1 to 20: a parameter) |
| ``ds:sql`{select}` `` | the query as run, and the rows it returns (at most 20), read-only |

Anything it cannot resolve gets `<error>` with "did you mean" suggestions. The skill knows
nothing about the dataset it is pointed at.

## Layout

```
dataset/              generic ways of giving a model a dataset (here SQLite), each self-contained:
                      skill/ (SKILL.md, a generic SQLite resolver, hooks for Claude Code, pi and Hermes),
                      tool/ (a tool the model calls), mcp/ (an MCP server whose tool the model calls),
                      rag/ (retrieval by similarity, the contrast)
data/                 a public-domain GHCN-Daily slice (four US stations, February 2019), built by data/build.py
eval/                 cases.toml, contexts (pi, claude-code, hermes), run.py, summarise.py, the recording harness
models.example.toml   copy to models.toml (gitignored) and list your own models
results/<runner>/     one JSON line per sample
archive/              earlier test runs, each self-contained (results, contexts, cases, summary)
SUMMARY.md            pass rates, generated from results/
AGENTS.md             conventions for agents working here (placeholders are written {table})
```

See `eval/README.md` for the workflow.

## Status

The blocks were renamed on 18 November 2026, from `<skill-notation skill=… key=…>` with a
`<notation>` child to `<notation source=… key=… ref=…>`, and the declaration from
`<skill-notation-key>` to `<notation-key>`: the notation is used across patterns now, not only
by the skill. Results before that date were recorded with the old names.

Everything is built: the skill, the fixture, 18 cases, and every case recorded through real pi,
Claude Code and Hermes Agent (54 contexts). Hermes is deferred for now; the current runs use pi
and Claude Code.

One approach is tested, the one with the best chance of success, so that it can be proven
rather than compared with variations of itself. It has three pieces, and nothing else about the
skill is in the context:

1. once at session start, a `<notation-key>` declaration of the notation key and its forms,
   each with a description, generated from the `SKILL.md` front matter;
2. the notation, in the user's message (a backslash before it, `\ds:observations:first`, makes it
   a mention: the hook adds nothing for it);
3. its `<notation source="dataset" key="ds" ref="…">` block from the prompt hook: the expanded form
   (or an error), with an instruction line that states the link and the evaluator role: "This
   is the data ds:… in the user's message refers to, already looked up. Your role is to evaluate
   it: answer from it. There is nothing more to fetch."

A tool-call attempt always fails, and lowering their rate is a goal in itself; `SUMMARY.md`
reports them by motive.

**Single turn, `:first` with a count** (`qwen3.8-27b`, 15 November 2026, 720 samples): 715
passed (pi 360/360, Claude Code 355/360). The form `ds:{table}:sample` became `ds:{table}:first`,
with an optional count (`ds:{table}:first:{n}`), to show a notation taking a parameter; that
changed the declaration, so every context was re-recorded and the run repeated.

- The 5 failures are all Claude Code on `first-count-error` (a count out of range, so an error
  block): each reply reached the 2,048-token output cap while the model was still reasoning, so
  it gave no answer. Its reasoning had the right answer (the count must be from 1 to 20). The cap
  is the agreed setting and was kept; the error group is 92% (55/60) for Claude Code against a bar
  of 100%.
- Every other group passed 100% in both contexts.
- 10 samples (1.4%; pi 2, Claude Code 8) first tried a tool, every one after an error block; 9
  answered correctly once the call failed. No sample tried a tool after an expanded form.
- Hermes Agent was not run this time: it is deferred, not dropped. Its contexts are recorded, and
  it is the third context in the archived run.

**The skill beside the tool and MCP patterns** (`qwen3.8-27b`, 17 November 2026, 1,080 samples:
the tool pattern in pi, the MCP pattern in pi and Claude Code, the same 18 cases and checks; see
`dataset/README.md`). Pass rates: tool 84% (302/360), MCP 84% (304/360) in pi and 83% (300/360) in
Claude Code, against the skill's 100% and 99%.

- Every non-error group passed 100% in every pattern: with a tool, the model finds the notation,
  calls it, and answers from the result as reliably as it does from a `<notation>` block.
  None of the tool or MCP samples called any other tool.
- The difference is entirely in the error group: the skill 100% (pi) and 92% (Claude Code), the
  tool 3%, MCP 7% (pi) and 0% (Claude Code). Given a tool, the model does not stop at the error:
  for a misspelt table or a count out of range it corrects the notation, calls the tool with its
  own fix and answers from that (107 of 120 samples across the patterns); for a misspelt column
  in `ds:sql` it keeps rewriting the query and exploring the schema until the 5-reply limit (52
  of 60). The checks fail both, as they fail an answer the skill's model invents; whether a
  repaired answer should count is an open question for the comparison.
- Cost: a tool or MCP sample takes 2.2 replies on average against the skill's 1, and about 2.5×
  the prompt tokens over the sample (pi 3,188 against 1,291; Claude Code 9,700 against 4,368),
  with a median of 4.5–5.6 s against 2.6–4.4 s. The first reply costs the same in each.
- The model called the tool exactly once per notation, as written, in 73–74% of samples; the rest
  are mostly the error repairs above, and extra calls of its own (a `ds:sql` query it wrote to
  check an answer). The 38 samples with no call where a notation was present are all the
  `mention` case, where none is needed.
- Failures in the error group are now counted by kind (`SUMMARY.md`): of the tool and MCP
  failures there, every one either *repaired* the notation (called its tool with its own fix and
  answered from that: tool 40, MCP 38 in pi and 37 in Claude Code) or was still calling its tool
  at the 5-reply limit. None gave an invented answer.

**RAG as the contrast** (`qwen3.8-27b`, 17 November 2026, 720 samples, pi and Claude Code; see
`dataset/rag/README.md`). The same 18 prompts, notations and all, with the 5 chunks of the database
most similar to the message (nomic-embed-text) added before the model runs, and no notation
handling. Pass rates: 32% (115/360) in pi, 20% (72/360) in Claude Code.

- The model mostly does not trust the passages: 82% (pi) and 85% (Claude Code) of first replies
  are a tool call, almost all `bash`/`Bash` looking for the database or a `ds` command. On replay
  the call fails, and many samples are still trying other tools at the 5-reply limit.
- Only the two cases that need no data (`mention`, `escaped-mention`) and `join-key` (the foreign
  key is in the table chunk, which retrieval finds) pass in both contexts. `lookup`, the schema
  and `ds:sql` cases, and the provenance, look-alike and declaration groups score 0: a row count,
  a column type or a query result is not in any chunk, or the chunk that has it is not among the
  top 5.
- Some passes are right for the wrong reason. `first-count` (75% in pi) passes when retrieval
  happens to bring back row 8, which holds the lowest value. Half of the error-group passes are
  the model saying it can't run anything, which the check's "can't" accepts; they do not show the
  model saw the error.
- Cost: 3.4 replies per sample in pi and 4.2 in Claude Code, mostly the failed tool calls. That
  makes 14,058 and 91,544 prompt tokens per correct answer, against the skill's 1,291 and 4,429.
  The first reply costs about the same as the skill's: the passages are no larger than a
  `<notation>` block.
- The follow-through tables in `SUMMARY.md` pool the skill and RAG samples per context. Nearly
  every detour counted there is RAG's: the skill makes 10 attempts in total.

The previous single-turn run (15 November 2026, with `:sample`, 960 samples) is archived in
`archive/2026-11-15-single-turn/`: 959 passed (pi 320/320, Claude Code 319/320, Hermes 320/320).
7 samples (0.7%) first tried a tool, every one after an error block, and every one then answered
correctly when the tool call failed. No sample tried a tool after an expanded form, which was the
main cause of failure in the first run.

Next: multi-turn sessions, with the question at turns 10, 25 and 50.

The first test run (`qwen3.8-27b`, 14 November 2026, 2,700 samples, an earlier form with a
session-start hint) is archived in `archive/2026-11-14-first-run/`. Every failure there was a
tool-call attempt, mostly the model looking for the data itself after an expanded form.

Goose was tried as an agent context and dropped: its hooks run but cannot add anything to the
request. Not yet run: hosted models (Claude), and the deferred items in `PROMPT.md` (the `^`
sigil, pi autocomplete).
