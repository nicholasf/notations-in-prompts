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
| `ds:<table>` | row count, columns, foreign keys |
| `ds:<table>:schema` | column types, nullability, primary key, and comments from the `CREATE TABLE` |
| `ds:<table>:sample` | the first 5 rows |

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
```

See `eval/README.md` for the workflow.

## Status

Everything is built: the skill, the fixture, 8 cases x 4 variants, contexts recorded through real
pi and Claude Code, and the runner. `SUMMARY.md` has the results so far: `qwen3.8-27b`, run
locally, 20 samples per cell. In the two agent contexts the hint and the instruction line together
are what make the model use the expanded form reliably (98-100%).

Next (`tasks/pending/`): a `ds:sql` notation that runs a read-only `SELECT`, and multi-turn
contexts (the notation 10, 25 and 50 turns into a session). Not yet run: hosted models (Claude),
and the deferred items in `PROMPT.md` (the `^` sigil, pi autocomplete).
