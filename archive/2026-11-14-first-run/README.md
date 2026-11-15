# First test run (2026-11-14), archived

The first runs of the eval, kept so they can be revisited. They are not the current baseline: the
form under test changed afterwards (a `<skill-notation-key>` XML declaration at session start,
`key=` on every block, no session-start hint, no `bare` context), so the results start again
from scratch in `results/`.

## What is here

| path | what |
|---|---|
| `results/local/qwen3.8-27b.jsonl` | every sample: 2,700, one JSON line each, with the model's answer and reasoning |
| `SUMMARY.md` | the summary as generated when the run was archived (pass rates, tool-call attempts by motive, timing) |
| `contexts/` | the contexts as they stood when archived (`bare`, `pi`, `claude-code`) |
| `cases.toml` | the cases and checks as they stood when archived |

## The run

- Model: `qwen3.8-27b` (digest `1fa50fc0489e`), on a local Ollama machine, temperature 0.7,
  20 samples per cell. Run on 14 November 2026 between 16:04 and 20:51 (UTC+11).
- Contexts: `bare` (generated), `pi` (recorded through pi 1.5.0) and `claude-code` (recorded
  through Claude Code 2.1.325), replayed as one turn with tool definitions removed.
- Variants: `hint`, `hint+instruction`, `bare-blocks`, `instruction`. Cases: the 8 original cases
  in every variant, and the 5 `ds:sql` cases in `hint+instruction` only.
- Scores are as re-scored on 2026-11-15: a tool-call attempt always fails (PR #15).

## Reading it

- Each sample's `context.file` names a path under `eval/contexts/`; the same file is under
  `contexts/` here. A sample whose `context.body_sha256` differs from that file's hash ran against
  an earlier version of it. That is the case for the `hint` and `hint+instruction` samples, whose
  hint wording changed twice: git history holds those versions (before PR #13, the hint without
  `ds:sql`; before PR #14, the hint with angle-bracket placeholders).
- `SUMMARY.md` here reports those samples in their own "earlier versions of the contexts"
  sections.
- Main findings: without the hint (`instruction`), 5 of 8 cases passed 95-100% in both agent
  contexts, `error` 100% in pi and 85% in claude-code, and the two `:sample` cases failed
  (pi 9/20 and 6/20, claude-code 3/20 and 2/20). Every failure was a tool-call attempt, mostly
  the model looking for the data itself after an expanded form.
