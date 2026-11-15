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
| `ds:{table}:first` | the first 5 rows, in table order |
| `ds:{table}:first:{n}` | the first n rows (a count from 1 to 20: a parameter) |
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

Everything is built: the skill, the fixture, 18 cases, and every case recorded through real pi,
Claude Code and Hermes Agent (54 contexts).

One approach is tested, the one with the best chance of success, so that it can be proven
rather than compared with variations of itself. It has three pieces, and nothing else about the
skill is in the context:

1. once at session start, a `<skill-notation-key>` declaration of the notation key and its forms,
   each with a description, generated from the `SKILL.md` front matter;
2. the notation, in the user's message (a backslash before it, `\ds:observations:first`, makes it
   a mention: the hook adds nothing for it);
3. its `<skill-notation skill="dataset" key="ds">` block from the prompt hook: the expanded form
   (or an error), with an instruction line that states the link and the evaluator role: "This
   is the data ds:… in the user's message refers to, already looked up. Your role is to evaluate
   it: answer from it. There is nothing more to fetch."

A tool-call attempt always fails, and lowering their rate is a goal in itself; `SUMMARY.md`
reports them by motive.

**Single turn, `:first` with a count** (`qwen3.8-27b`): running. The form `ds:{table}:sample`
became `ds:{table}:first`, with an optional count (`ds:{table}:first:{n}`), to show a notation
taking a parameter; that changed the declaration, so every context was re-recorded (18 cases,
54 contexts) and the run is repeated.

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
