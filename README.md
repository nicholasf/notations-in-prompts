# skill-notation-example

A working example of a *skill notation*, and a record of whether LLMs actually use it.

A notation is a short reference typed into a prompt, such as `^ds:observations`. A prompt
hook finds it, resolves it, and adds its expanded form to the context after the prompt:

```xml
<skill-notation skill="datasets">
  <notation>^ds:observations</notation>
  <expanded>Dataset observations: ... rows. Columns: ...</expanded>
</skill-notation>
```

The hook is deterministic and can be tested as usual. Whether a model relates the expanded
form to the notation is a behaviour, not a contract, so this repository measures it:
recorded contexts are replayed against pinned models and the scores are kept.

## Planned layout

```
skill/                the example skill: SKILL.md, a generic SQLite resolver, hooks
data/                 a public-domain dataset slice, built by a committed script
contexts/<harness>/   recorded requests (bare, pi, claude-code) and their provenance
cases.toml            prompts and pass checks
models.example.toml   copy to models.toml (gitignored) and list your own models
run.py                replay contexts x models x N, score, append results
results/<runner>/     one JSON line per sample
```

## Status

Scaffold only.
