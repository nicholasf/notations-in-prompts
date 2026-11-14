# skill-notation-example

A working example of a *skill notation*, and a record of whether LLMs actually use it.

A notation is a short reference typed into a prompt, such as `ds:observations`. A prompt
hook finds it, resolves it, and adds its expanded form to the context after the prompt:

```xml
<skill-notation skill="dataset">
  <notation>ds:observations</notation>
  <expanded>Dataset observations: ... rows. Columns: ...</expanded>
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

## Planned layout

```
dataset-skill/        the skill: SKILL.md, a generic SQLite resolver, hooks for Claude Code and pi
data/                 a public-domain dataset slice, built by a committed script
eval/                 contexts (bare, pi, claude-code), cases.toml, run.py, the harness
models.example.toml   copy to models.toml (gitignored) and list your own models
results/<runner>/     one JSON line per sample
SUMMARY.md            pass rates, generated from results/
```

## Status

Planned; see `tasks/pending/`. Nothing is built yet.
