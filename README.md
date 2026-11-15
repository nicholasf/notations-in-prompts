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

Everything is built for Phase 1: the skill, the fixture, 15 cases, and every case recorded in
every variant through real pi, Claude Code and Hermes Agent (270 contexts). `SUMMARY.md` has no
results yet.

The pattern under test has three pieces, and nothing else about the skill is in the context:

1. the notation, in the user's message;
2. its `<skill-notation skill="dataset" key="ds">` block from the prompt hook: the expanded form
   (or an error), optionally with an `<instruction>` line;
3. optionally, a `<skill-notation-key>` declaration of the key and its forms from the
   session-start hook, once, generated from the `SKILL.md` front matter.

**Phase 1** chooses one exact form of that pattern. The six candidates (`f1`–`f6` in
`eval/cases.toml`) are the declaration absent or present, times the instruction line absent,
stating the link ("This is what ds:… in the user's message refers to. Answer from it."), or
stating the link and an evaluator role ("…already looked up. Your role is to evaluate it: answer
from it. There is nothing more to fetch."). Each is run on the seven cases that separate them
best, in all three contexts, 20 samples each (2,520). The form is judged on tool-call rate first
(a tool-call attempt always fails, and lowering their rate is a goal in itself), then pass rate,
then context cost. **Phase 2** runs every case in the chosen form, then multi-turn sessions.

The first test run (`qwen3.8-27b`, 14 November 2026, 2,700 samples, an earlier form with a
session-start hint) is archived in `archive/2026-11-14-first-run/`. Every failure there was a
tool-call attempt, mostly the model looking for the data itself after an expanded form.

Goose was tried as an agent context and dropped: its hooks run but cannot add anything to the
request. Not yet run: hosted models (Claude), and the deferred items in `PROMPT.md` (the `^`
sigil, pi autocomplete).
