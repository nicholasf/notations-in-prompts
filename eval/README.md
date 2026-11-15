# eval: does a model use the expanded form?

Everything up to the context window is deterministic and tested elsewhere. This directory
measures what is not: how often a model relates a `<skill-notation>` block to the notation in
the prompt, per model, context and case.

## The pieces

| Path | What it does |
|---|---|
| `cases.toml` | the cases (prompts and checks against the fixture's planted values) and the approach under test (declaration, instruction line) |
| `sessions.toml` | the sessions: the turn positions, and the 49 earlier turns (prompts and scripted replies) that come before a case's prompt |
| `contexts/pi/`, `contexts/claude-code/`, `contexts/hermes/` | real requests recorded through each harness by `harness/record.py`: `{case}--approach.json` for a first message, `{case}--approach--turn{n}.json` for turn n of a session |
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
- **Case**: a prompt and its checks. **The approach**: the one form under test, the
  `<skill-notation-key>` declaration at session start and the instruction line stating the link
  and the evaluator role in every block (`eval/cases.toml` has it as its one variant). **Cell**:
  one context × case. **Sample**: one call, scored.
- **Turn position**: where in a session the case's prompt comes. Turn 1 is a first message. At
  turn 10, 25 or 50 the earlier turns of `sessions.toml` come first, run through the real
  harness one by one with the stub giving each its scripted reply. The history then holds their
  blocks and replies, and the declaration was sent once, at session start. The earlier turns
  use every form, with look-alikes of the cases' notations, and none shows a value a case is
  scored on. A **stale** case asks its question early on against the real data, and then again
  at the position after the data has changed: the newest block must win.
- **Notation**: `ds:observations` as typed. **Expanded form**: what it resolves to.
  **`<skill-notation>` block**: the notation and its expanded form (plus the `<instruction>`
  line). **Error block**: a block for a notation that could not be resolved.
  **`<skill-notation-key>` declaration**: the notation key and its forms, each a `<pattern>` and
  a `<description>`, sent once at session start (generated from the `SKILL.md` front matter).
- **Tool-call attempt**: an answer that tries to call a tool instead of answering: a real call,
  one written out as text, or the model writing its own `<skill-notation>` block. Tools are
  removed on replay, so it never answered: a tool-call attempt always fails, and is reported
  apart, with its motive (`eval/toolcalls.py`).

## Workflow

```
python3 eval/harness/record.py --harness pi --all      # record every cell through a harness (pi, claude-code, hermes)
python3 eval/harness/record.py --harness pi --sessions # record every cell at every session position
cp models.example.toml models.toml                     # once; list your models (gitignored)
python3 eval/run.py --model <name> -n 20               # resumes if interrupted
python3 eval/rescore.py                                # after changing a check in cases.toml
python3 eval/summarise.py                              # regenerate SUMMARY.md
python3 eval/harness/scan_personal.py results/*/*.jsonl eval/contexts/*/*.json   # before committing
```

The single-turn run: every case in every context, 20 samples each, with follow-through so a
tool-call attempt is followed to the end (18 cases × 3 contexts × 20 = 1,080 samples):

```
python3 eval/run.py --model qwen3.8-27b -n 20 --follow-through
```

The session run: every case at turns 10, 25 and 50 in every context (17 cases × 3 positions ×
3 contexts × 20 = 3,060 samples), with a context window large enough for 50 turns:

```
python3 eval/run.py --model qwen3.8-27b -n 20 --follow-through --turns 10,25,50 --num-ctx 65536
```

`run.py` records the model's digest or exact ID, the decoding settings and the context's hash
with every sample, and never the endpoint. Samples are seeded by their index, so a cell's
samples are the same requests on every run; raising `-n` adds samples rather than repeating them.
Evals run locally: the repository has no self-hosted runners, and public CI only checks formats
and that `SUMMARY.md` matches `results/`.
