# skill-notation-example

A working example of a *skill notation*, and a record of whether LLMs actually use it.

A notation is a short reference typed into a prompt, such as `ds:observations`. A prompt
hook finds it, resolves it, and adds its expanded form to the context after the prompt:

```xml
<skill-notation skill="dataset" key="ds">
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
dataset-skill/        the skill: SKILL.md, a generic SQLite resolver, hooks for Claude Code, pi and Hermes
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

Everything is built: the skill, the fixture, 13 cases, contexts recorded through real pi,
Claude Code and Hermes Agent, and the runner. Results start again from scratch for the new baseline, so
`SUMMARY.md` has none yet.

The pattern under test is the notation in the user's message, followed in a later message by its
`<skill-notation>` block (the expanded form, and optionally an `<instruction>` line), with
optionally a `<skill-notation-key>` declaration of the notation key at session start. Nothing
else about the skill is in the context. Tool-call attempts always fail, and lowering their rate
is a goal in itself; `SUMMARY.md` reports them by motive.

The first test run (`qwen3.8-27b`, 14 November 2026, 2,700 samples) is archived in
`archive/2026-11-14-first-run/`. Without any session-start text, 5 of 8 cases passed 95-100%
in both agent contexts and the two `:sample` cases failed; every failure was a tool-call
attempt, mostly the model looking for the data itself after an expanded form.

A replay that sends a failed tool call's error back and lets the model carry on
(`run.py --follow-through`) is built. Goose was tried as an agent context and dropped: its hooks
run but cannot add anything to the request. Next (`tasks/pending/`): choosing the leanest
form of the notation, with or without a `<skill-notation-key>` declaration at session start
(generated from the front matter) and with or without the `<instruction>` line; then every case,
and multi-turn sessions, in that one form. Not yet run: hosted models (Claude), and the deferred
items in `PROMPT.md` (the `^` sigil, pi autocomplete).
