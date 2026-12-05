# notations-in-prompts: agent instructions

> **Superseded in part (2026-11-15).** This is the original plan. Since then the session-start
> hint and the `bare` context were removed, a `<skill-notation-key>` declaration and `key=` on
> blocks were added, and one approach is tested rather than variants. On 2026-11-18 the blocks
> became `<notation source=… key=… ref=…>` and the declaration `<notation-key>`. README.md
> describes the current design.

## Working rules

- Do not make a code change without getting my approval first.
- Prefer scripted logic in Python over instructions in command.md (an Anthropic-only convention).
- Track the work with the track-tasks skill (`/track-tasks`): create tasks in `tasks/pending/`,
  complete them into `tasks/completed/`, and keep `development-log.md` up to date.
  Break the plan below into tasks before starting, and show me them first.
- This repository will be public. Never commit personal details: home paths, email addresses,
  real hostnames, or anything from my own harness configs.

## Background

A *skill notation* is a short reference typed into a prompt, such as `ds:observations`. The key
(`ds`) is declared in SKILL.md front matter as `metadata.notation-key`. A prompt hook finds
notations in the user's prompt, resolves each payload, and adds the result after the prompt as an
expanded form:

```xml
<skill-notation skill="dataset">
  <notation>ds:observations</notation>
  <expanded>Table observations: ... rows. Columns: ...</expanded>
</skill-notation>
```

An unresolvable notation gets `<error>` (with "did you mean" suggestions) in place of `<expanded>`.
The `<notation>` text is the notation as typed, so it matches the user's message verbatim.

The reference implementations are in two sibling repos (the user's own):
- `../topology-skill`: `src/topology/resolve_notation.py` (finding, resolving, building expanded
  forms, autocomplete handles), `src/topology/hooks.py` (session-start and prompt hooks for Claude
  Code, pi and goose), `hooks/pi/topology.ts` (pi extension and autocomplete), and
  `tests/harness/` (real harness binaries against `stub_model.py`, a fake provider that records
  request bodies). The unmerged branch `feature/prefix-cache-harness` adds `run_prefix_cache.py`,
  `run_replay.py` and reusable session builders.
- `../track-tasks-skill`: the `^task` notation. Its SKILL.md has an explicit "Notation" section
  telling the model how to treat the block; topology's does not.

### Why this repository exists

Everything up to the context window is deterministic and already tested with a mocked provider:
parsing, resolving, the XML shape, delivery through real harnesses, prefix-cache stability. What has
never been tested is whether a model actually relates the expanded form to the notation. Nothing
enforces it. Models infer it from the matching `<notation>` text, the XML grouping, and a one-line
session-start hint ("... is followed by `<skill-notation>` blocks, each pairing the notation with its
expanded form").

That is a behaviour, not a contract: probabilistic, model-dependent and context-dependent. So this
is an eval, not a test. It measures how often the link works, per model, per case, per prompt
design, and keeps the record. It is only worth running to the extent that it informs a decision:
whether an explicit instruction in each expanded form helps, which models are reliable enough, and
whether a model update or format change caused a regression.

## Design decisions so far

1. **A vanilla example skill**, not topology: `dataset/skill/` (`name: dataset`, Python package
   `dataset_skill`), notation key `ds`. It has no private data, works on its own, and the resolver is
   small enough to read.
2. **A generic SQLite resolver**, reusable on any SQLite file. Introspection maps onto the notation:
   - `ds:{table}`: row count, columns, foreign keys (`sqlite_master`, `PRAGMA table_info`,
     `PRAGMA foreign_key_list`, `COUNT(*)`)
   - `ds:{table}:schema`: column types, nullability, primary key, and any SQL comments in the
     `CREATE TABLE` (this is where a dataset states units)
   - `ds:{table}:sample`: the first 5 rows
   - unknown table or view, or too many parts: `<error>` with `difflib` suggestions

   Tables match case-insensitively; views are treated like tables. Define it behind a small
   interface (list handles, expand a handle, suggest close matches) so a GraphQL backend can be
   added later. Use the same expanded-form format as topology so that results transfer. Standard
   library only.

   **Finding notations (stricter than topology's finder).** A notation starts at the start of the
   prompt, after whitespace, or after an opening delimiter (`` ` ``, `(`, `[`, `{`, `"`, `'`); then
   the key `ds`; then one or more `:identifier` segments (`[A-Za-z_][A-Za-z0-9_]*`). It ends at the
   first character that cannot continue an identifier, so closing backticks and sentence
   punctuation are never part of it. All segments are captured, so `ds:a:b:c` is an error rather
   than silently truncated. A hyphen straight after a segment means it is not a notation. A bare
   `ds` is not a notation. `<notation>` holds exactly the matched text; duplicates are expanded once.
3. **The skill and the dataset are separate.** `dataset/skill/` never refers to `data/` or `eval/`,
   or to any table, column or unit of the fixture; it gets its database path from configuration.
   Its tests build their own synthetic database. `data/` contains no skill code. Only `eval/` refers
   to both. A guard test enforces this.
4. **Data: a public-domain slice that no model can have memorised.** Famous sample databases
   (Chinook, Northwind, Iris) are in training data, so a correct answer might come from memory
   rather than the expansion. Use a fixed slice of a large public-domain dataset instead. The first
   choice is **NOAA GHCN-Daily** (US government, public domain): a `stations` table and an
   `observations` table for a few stations over one month, which gives a natural join. The fallback
   is the USGS earthquake catalog (one table). `data/build.py` downloads a pinned source file and
   cuts the slice into SQLite, so the slice is reproducible and can be inspected. The built
   `.sqlite` files are committed with their hashes. Confirm the licence before committing.
5. **Record contexts, then replay them against real models.** Record each harness's real request
   once against a stub provider, then replay the recorded bodies to real models. This keeps the
   real harness context but makes the model the only variable. There are three context levels:
   - `bare`: a minimal system prompt plus the expanded forms (the model's baseline ability)
   - `pi`: recorded through real pi (OpenAI Chat Completions format; replays to Ollama)
   - `claude-code`: recorded through real Claude Code (Anthropic Messages format). Decide whether
     to publish Anthropic's system prompt verbatim, or to store a hash of it plus the blocks we
     control.

   Recording must happen only in a throwaway world (isolated config dirs, fixture data). Scan
   recordings for personal details before committing.
6. **A config layer for models.** `models.example.toml` is committed and `models.toml` is
   gitignored; each user lists their own models. Pin models exactly (an Ollama manifest digest, an
   exact Anthropic model ID) and record the digest or ID, decoding settings and context hash with
   every result.
   - **Set `num_ctx` explicitly for Ollama.** The default silently truncates long contexts, which
     can cut the notation blocks themselves. Check that the prompt token count returned matches the
     context sent.
7. **No self-hosted runners.** The repository is public, so running there could let a pull request
   from a fork execute code on private machines. Evals run locally. Results are committed under
   `results/{dataset}/<runner-name>/` as one JSON line per sample. Public CI only validates formats and
   recomputes `SUMMARY.md`.
8. **Tool calls.** Recorded requests contain tool definitions, so a model may call a tool instead
   of answering. Strip tools for the main run, and log tool calls in a side run.

## Cases (score with string checks, N runs each)

The data is a fixture, so its *planted values* (row counts, column names, station IDs, extreme
readings) cannot be guessed. If one appears in an answer, it came from the expanded form.

- **Lookup:** "How many rows are in `ds:observations`?"
- **Schema reading:** a question whose answer depends on a column's unit or encoding as stated in
  the schema (for example, GHCN stores temperatures in tenths of a degree), not on what a model
  would assume.
- **Sample reading:** "What is the highest value in `ds:observations:sample`?"
- **Two notations:** a join across `ds:stations` and `ds:observations`.
- **Counterfactual:** the same prompt against a fixture with one value changed; the answer must
  follow the change.
- **Error:** `ds:observation` must surface the error or the suggestion, never an invented answer.
- **Mention versus use:** a prompt that talks *about* a notation; the hook expands it anyway, and
  the model must answer the actual question.
- **Variants:** with and without the session-start hint, and with and without an explicit
  instruction line in each expanded form.

## Repository layout (scaffold already present)

```
dataset/skill/               THE SKILL: works on any SQLite file
  SKILL.md                   name: dataset, metadata.notation-key: ds
  src/dataset_skill/         backend interface, SQLite backend, notation finder, hooks
  harnesses/claude-code/     settings.example.json
  harnesses/pi/              pi extension (expansion only)
  tests/                     synthetic DB only; never reads data/
data/                        THE DATASETS: no skill code
  build.py                   stdlib only: download, verify, cut each slice (--dataset us|au)
  README.md                  provenance, licence, planted values
  {id}/                      one per dataset (us, au), the same files in each:
    raw/, SOURCES.toml       the slice; pinned URLs, sha256, licence
    ghcn.sqlite, ghcn-counterfactual.sqlite, and their RAG indexes
eval/                        THE EVAL: points the approaches at a dataset
  {id}/                      one per dataset (us, au), the same files in each:
    cases.toml               prompts, variants, pass checks (contains / not-contains / regex)
    sessions.toml            the earlier turns of a session
    contexts/<harness>/      recorded requests (pi, claude-code, hermes) and their provenance
    overview.md              the dataset section of SUMMARY-{id}.md
  harness/                   stub_model.py, record.py, scan_personal.py
  datasets.py                the datasets and where their files are
  run.py                     replay contexts x models x N, score, append results
  summarise.py               results/{id}/ -> SUMMARY-{id}.md, overview.md -> SUMMARY.md
  tests/                     scorer and format validation (what public CI runs)
results/{id}/<runner>/       one JSON line per sample: context hash, model digest/ID, settings, answer, pass
models.example.toml, SUMMARY.md, tasks/, development-log.md
```

## Suggested order

1. `data/build.py` and the NOAA slice (check the source and licence with me first).
2. The resolver and SKILL.md, with pytest unit tests.
3. Hooks for Claude Code and pi; the stub provider and recorder (adapt from topology-skill).
4. `cases.toml` and the `bare` contexts; `run.py` against one model end to end.
5. The pi and claude-code contexts; full runs against two local qwen models and one Claude model;
   `SUMMARY.md`.

## Deferred

- **The `^` sigil.** Optional in principle (`^ds:observations`); in practice only useful as pi's
  autocomplete trigger. Not handled here; notations are written without it.
- **pi autocomplete**, which depends on the sigil. The pi extension only expands notations.
- **Listing all tables** with a bare `ds`, which needs the sigil to avoid matching the plain word.
