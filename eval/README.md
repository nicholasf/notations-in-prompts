# eval: does a model use the expanded form?

Everything up to the context window is deterministic and tested elsewhere. This directory
measures what is not: how often a model relates a `<skill-notation>` block to the notation in
the prompt, per model, context, case and variant.

## The pieces

| Path | What it does |
|---|---|
| `cases.toml` | the cases (prompts and checks against the fixture's planted values) and the variants (declaration, instruction line) |
| `contexts/pi/`, `contexts/claude-code/`, `contexts/hermes/` | real requests recorded through each harness by `harness/record.py` |
| `run.py` | replays contexts against models from `models.toml`, N times each, and appends results |
| `rescore.py` | re-scores stored answers after a check in `cases.toml` changes, without calling a model |
| `summarise.py` | `results/` → `SUMMARY.md` |
| `harness/` | the stub model, the recorder and the personal-details scanner |

## Terms

- **Context**: what surrounds the prompt. `pi`, `claude-code` and `hermes` are real requests
  recorded once through each harness against a local stub model, then replayed to the
  model under test as one turn with tool definitions removed. No harness runs during the eval
  and no hosted model is called unless `models.toml` names one. Each harness places the blocks
  its own way: pi and Claude Code in a message after the user's, Hermes appended to the user's
  own message (its hooks can add context nowhere else). Goose was tried and is not a context:
  its hooks run, but what they print never reaches the request.
- **Case**: a prompt and its checks. **Variant**: the form under test, one of the six Phase 1
  candidates `f1`–`f6`: the `<skill-notation-key>` declaration at session start or none, times
  the `<instruction>` line in each block (none, `link`, or `role`). **Cell**: one context × case
  × variant. **Sample**: one call, scored.
- **Notation**: `ds:observations` as typed. **Expanded form**: what it resolves to.
  **`<skill-notation>` block**: the notation and its expanded form (plus the `<instruction>`
  line in some variants). **Error block**: a block for a notation that could not be resolved.
  **`<skill-notation-key>` declaration**: the notation key and its forms, each a `<pattern>` and
  a `<description>`, sent once at session start (generated from the `SKILL.md` front matter).
- **Tool-call attempt**: an answer that tries to call a tool instead of answering: a real call,
  one written out as text, or the model writing its own `<skill-notation>` block. Tools are
  removed on replay, so it never answered: a tool-call attempt always fails, and is reported
  apart, with its motive (`eval/toolcalls.py`).

## Workflow

```
python3 eval/harness/record.py --harness pi --all      # record every cell through a harness (pi, claude-code, hermes)
cp models.example.toml models.toml                     # once; list your models (gitignored)
python3 eval/run.py --model <name> -n 20               # resumes if interrupted
python3 eval/rescore.py                                # after changing a check in cases.toml
python3 eval/summarise.py                              # regenerate SUMMARY.md
python3 eval/harness/scan_personal.py results/*/*.jsonl eval/contexts/*/*.json   # before committing
```

Phase 1 (choosing the form) runs seven cases in all six variants, with follow-through so a
tool-call attempt is followed to the end:

```
python3 eval/run.py --model qwen3.8-27b -n 20 --follow-through \
    --cases sample,sample-scope,counterfactual,error,sql-error,sql-lookalike,declaration-read
```

That is 7 cases × 6 variants × 3 contexts × 20 = 2,520 samples. Phase 2 runs every case in the
chosen variant (`--variants f…`).

`run.py` records the model's digest or exact ID, the decoding settings and the context's hash
with every sample, and never the endpoint. Samples are seeded by their index, so a cell's
samples are the same requests on every run; raising `-n` adds samples rather than repeating them.
Evals run locally: the repository has no self-hosted runners, and public CI only checks formats
and that `SUMMARY.md` matches `results/`.
