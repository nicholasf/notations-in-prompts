# skill-notation-example

A working example of a *skill notation*, and a record of whether LLMs actually use it.

A notation is a short reference typed into a prompt, such as `ds:observations`. A prompt
hook finds it, resolves it, and adds its expanded form to the context after the prompt:

```xml
<skill-notation skill="dataset">
  <notation>ds:observations</notation>
  <expanded>Table observations: ... rows. Columns: ...</expanded>
</skill-notation>
```

The hook is deterministic and can be tested as usual. Whether a model relates the expanded
form to the notation is a behaviour, not a contract, so this repository measures it:
recorded contexts are replayed against pinned models and the scores are kept.

## The example skill

`dataset-skill/` resolves notations against any SQLite file:

| Notation | Expands to |
|---|---|
| `ds:{table}` | row count, columns, foreign keys |
| `ds:{table}:schema` | column types, nullability, primary key, and comments from the `CREATE TABLE` |
| `ds:{table}:sample` | the first 5 rows |
| ``ds:sql`{select}` `` | the query as run, and the rows it returns (at most 20), read-only |

Anything it cannot resolve gets `<error>` with "did you mean" suggestions. The skill knows
nothing about the dataset it is pointed at.

## Layout

```
dataset-skill/        the skill: SKILL.md, a generic SQLite resolver, hooks for Claude Code and pi
data/                 a public-domain GHCN-Daily slice (four US stations, February 2019), built by data/build.py
eval/                 cases.toml, contexts (bare, pi, claude-code), run.py, summarise.py, the recording harness
models.example.toml   copy to models.toml (gitignored) and list your own models
results/<runner>/     one JSON line per sample
SUMMARY.md            pass rates, generated from results/
AGENTS.md             conventions for agents working here (placeholders are written {table})
```

See `eval/README.md` for the workflow.

## Status

Everything is built: the skill, the fixture, 8 cases x 4 variants plus 5 `ds:sql` cases, contexts
recorded through real pi and Claude Code, and the runner. `SUMMARY.md` has the results so far:
`qwen3.8-27b`, run locally, 20 samples per cell.

The pattern under test is the notation in the user's message, followed in a later message by its
`<skill-notation>` block: the expanded form and an `<instruction>` line. Nothing else about the
skill is in the context. That is the `instruction` variant. In it, 5 of the 8 cases pass 95-100%
of samples in both agent contexts, and `error` passes 100% in pi and 85% in claude-code. The two
`:sample` cases fail in the agent contexts (pi 9/20 and 6/20, claude-code 3/20 and 2/20).

Every failure is a tool-call attempt (16% of samples in pi, 24% in claude-code), and a
tool-call attempt always fails. Most attempts look for the data itself: the model reads the five
rows, then goes to look for the whole table. Across all variants, about a third of the attempts
after an expanded form came after the model had already worked out the answer.
Lowering the tool-call rate is a goal in itself; `SUMMARY.md` reports attempts by motive. The
session-start hint is measured as a separate variant; the pattern is not meant to rely on it.

Next (`tasks/pending/`): what the model does after a failed tool call (a replay that sends the
failure back and lets it carry on); goose as a third agent context; then choosing the leanest
form of the notation, with or without a `<skill-notation-key>` declaration at session start
(generated from the front matter) and with or without the `<instruction>` line; then every case,
and multi-turn sessions, in that one form. Not yet run: hosted models (Claude), and the deferred
items in `PROMPT.md` (the `^` sigil, pi autocomplete).
