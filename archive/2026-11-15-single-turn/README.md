# Single-turn run (2026-11-15), archived

The single-turn run of the approach, kept so it can be revisited. It is not the current
baseline: afterwards the `ds:{table}:sample` form was renamed `ds:{table}:first` and given an
optional count (`ds:{table}:first:{n}`). That changed the `<skill-notation-key>` declaration in
every context, so the results start again in `results/`.

## What is here

| path | what |
|---|---|
| `results/local/qwen3.8-27b.jsonl` | every sample: 960, one JSON line each, with the model's answer, reasoning and follow-through steps |
| `SUMMARY.md` | the summary as generated when the run was archived |
| `contexts/` | the 48 contexts as they stood (`pi`, `claude-code`, `hermes`) |
| `cases.toml` | the cases and checks as they stood |

## The run

- Model: `qwen3.8-27b` (digest `1fa50fc0489e`), on a local Ollama machine, temperature 0.7,
  `num_ctx` 32768, 20 samples per cell, with follow-through after tool-call attempts. Run on
  15 November 2026 between 12:47 and 14:02 (UTC+11).
- Contexts: pi 1.5.0, Claude Code 2.1.325 and Hermes Agent 0.19.0, one turn each, replayed with
  tool definitions removed.
- The approach: the `<skill-notation-key>` declaration (forms `ds:{table}`, `ds:{table}:schema`,
  `ds:{table}:sample`, ``ds:sql`{select}` ``, each with a description) and the instruction line
  stating the link and the evaluator role. 16 cases.

## Reading it

- Each sample's `context.file` names a path under `eval/contexts/`; the same file is under
  `contexts/` here, and its hash matches the sample's `context.body_sha256`.
- Main findings: 959 of 960 passed (pi 320/320, Claude Code 319/320, Hermes 320/320). The one
  failure ran out of output tokens while still reasoning about an error block. 7 samples (0.7%)
  first tried a tool, every one after an error block, and every one then answered correctly once
  the tool call failed. No sample tried a tool after an expanded form.
