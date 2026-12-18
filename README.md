# notations-in-prompts

A working example of a *notation* in a prompt, and a record of whether LLMs actually use it. See [Notations - A Verification of a Context Injection Pattern Using Qwen3.8-27B](https://nicholasf.dev/blog/notations-a-verification-of-a-context-injection-pattern-using-qwen3-8-27b/) for a detailed explanation.

A notation is a short reference typed into a prompt, such as `ds:observations`. A prompt
hook finds it, resolves it, and adds its expanded form to the context after the prompt:

```xml
<notation source="dataset" key="ds" ref="ds:observations">
  <expanded>Table observations: ... rows. Columns: ...</expanded>
</notation>
```

The hook is deterministic and can be tested as usual. Whether a model relates the expanded
form to the notation is a behaviour, not a contract, so this repository measures it:
recorded contexts are replayed against pinned models and the scores are kept.

## The example skill

`dataset/skill/` resolves notations against any SQLite file:

| Notation | Parameters | Expands to |
|---|---|---|
| `ds:{table}` | `{table}`: a table or view name, any case | row count, columns, foreign keys |
| `ds:{table}:schema` | `{table}` | column types, nullability, primary key, and comments from the `CREATE TABLE` |
| `ds:{table}:first` | `{table}` | the first 5 rows, in table order |
| `ds:{table}:first:{n}` | `{table}`; `{n}`: a count from 1 to 20 | the first n rows, in table order |
| ``ds:sql`{select}` `` | `{select}`: one `SELECT` or `WITH … SELECT`, in backticks, on one line | the query as run, and the rows it returns (at most 20), read-only, stopped after 2 seconds |

Anything it cannot resolve gets `<error>` with "did you mean" suggestions. The skill knows
nothing about the dataset it is pointed at.

## Layout

```
dataset/              the four approaches to giving a model a dataset (here SQLite), each self-contained:
                      skill/ (SKILL.md, a generic SQLite resolver, hooks for Claude Code, pi and Hermes),
                      tool/ (a tool the model calls), mcp/ (an MCP server whose tool the model calls),
                      rag/ (retrieval by similarity, the counterpoint)
data/us/, data/au/    the two GHCN-Daily fixtures (four US stations, February 2019; four Australian
                      stations, February 2026), the same files in each, built by data/build.py
eval/us/, eval/au/    each dataset's cases.toml, sessions.toml and recorded contexts (pi, claude-code, hermes)
eval/                 run.py, summarise.py and the recording harness, shared by both (--dataset us|au)
models.example.toml   copy to models.toml (gitignored) and list your own models
results/us/, results/au/   one JSON line per sample, under results/{id}/<runner>/
archive/              earlier test runs, each self-contained (results, contexts, cases, summary)
SUMMARY.md            the summary: the approaches, both datasets, the evals and the results
SUMMARY-us.md         the US dataset and its full tables, generated from results/us/
SUMMARY-au.md         the Australian dataset and its full tables, generated from results/au/
AGENTS.md             conventions for agents working here (placeholders are written {table})
```

See `eval/README.md` for the workflow.

## Status

The blocks were renamed on 18 November 2026, from `<skill-notation skill=… key=…>` with a
`<notation>` child to `<notation source=… key=… ref=…>`, and the declaration from
`<skill-notation-key>` to `<notation-key>`: the notation is used across approaches now, not only
by the skill. Results before that date were recorded with the old names.

Everything is built: the four approaches, the fixture, 23 cases (18 asked as single turn, and 5
asked only inside sessions: four stale cases and `recall`), and 1,128 contexts recorded through
real pi (642), Claude Code (468) and Hermes Agent (18). Hermes is deferred for now; the current
runs use pi and Claude Code.

### The four approaches

The same `ds` notation, resolved to the same expanded form, reaches the model in four ways
(`dataset/README.md`):

| Approach | How the notation is handled | Harnesses | Variant in `eval/{id}/cases.toml` |
|---|---|---|---|
| **Skill** | A hook resolves it before the model runs and adds a `<notation>` block | pi, Claude Code | `approach` |
| **Tool** | The model calls a native `sqlite_resolve` tool itself | pi | `tool`, `tool-role` |
| **MCP** | The same as Tool, but the tool comes from an MCP server | pi, Claude Code | `mcp`, `mcp-role` |
| **RAG** | Not resolved: the 5 database chunks most similar to the message are added. The counterpoint | pi, Claude Code | `rag` |

The Skill is the specification being proven. It has three pieces, and nothing else about the
skill is in the context:

1. once at session start, a `<notation-key>` declaration of the notation key and its forms,
   each with a description, generated from the `SKILL.md` front matter;
2. the notation, in the user's message (a backslash before it, `\ds:observations:first`, makes it
   a mention: the hook adds nothing for it);
3. its `<notation source="dataset" key="ds" ref="…">` block from the prompt hook: the expanded form
   (or an error), with an instruction line that states the link and the evaluator role: "This
   is the data ds:… in the user's message refers to, already looked up. Your role is to evaluate
   it: answer from it. There is nothing more to fetch."

A tool-call attempt always fails on replay, and lowering their rate is a goal in itself;
`SUMMARY-us.md` and `SUMMARY-au.md` report them by motive.

### The evals

| Eval | What it asks |
|---|---|
| **Single turn** | All 18 cases, each as the first message of a session |
| **Error cases** | The 3 cases in the error group, as single turn: the answer must report the error, not guess |
| **Sessions** | The 18 cases at turn 10, 25 or 50 of a *typical* or a *heavy* session: the context-rot test |
| **Stale** | Sessions only, 4 cases: the data changes between two askings, and the answer must follow the new value |
| **Recall** | Sessions only: a value shown 47 turns earlier, asked about without repeating the notation |

### Test your own model

The recorded contexts are committed, so testing another model needs neither pi nor Claude Code:
`eval/run.py` replays them against it and scores the answers. It needs Python 3.11 or later and
nothing else.

1. Copy the example models file. `models.toml` is gitignored, and nothing in it (the endpoint, the
   key variable) is written to the results.

   ```
   cp models.example.toml models.toml
   ```

2. Add your model to `models.toml`. For any OpenAI-compatible endpoint (`run.py` adds
   `/v1/chat/completions`):

   ```toml
   [runner]
   name = "mine"                         # results go to results/{dataset}/mine/

   [[model]]
   name = "my-model"                     # used with --model and in the results file name
   provider = "openai-compatible"        # ollama | openai-compatible | anthropic
   endpoint = "https://my-host.example.com"
   model = "exact-model-id"
   api_key_env = "MY_API_KEY"            # the name of the environment variable holding the key
   num_predict = 2048
   temperature = 0.7
   ```

   For a model served by Ollama, copy the `ollama` entry in `models.example.toml` instead.

3. Run the evals on each dataset. Runs resume if interrupted; `--dry-run` lists what would run.

   ```
   python3 eval/run.py --dataset us --model my-model --contexts pi,claude-code -n 20 --follow-through
   python3 eval/run.py --dataset us --model my-model --contexts pi,claude-code -n 10 --follow-through \
       --turns 10,25,50 --num-ctx 65536
   python3 eval/run.py --dataset au --model my-model --contexts pi,claude-code -n 20 --follow-through
   python3 eval/run.py --dataset au --model my-model --contexts pi,claude-code -n 10 --follow-through \
       --turns 10,25,50 --num-ctx 65536
   ```

   These are the settings behind the published results. `--dataset` is required: no dataset is
   the default.

4. Regenerate the summaries: `python3 eval/summarise.py`.

**Tool and MCP replay through Ollama only.** Answering their tool calls is written for Ollama's chat
format, so with an `openai-compatible` or `anthropic` model `run.py` refuses those approaches.
`--variants approach,rag` runs the other two (`approach` is the Skill). To test all four, serve
the model through Ollama.

A hosted provider (`anthropic`) needs an explicit `--max-requests`, so a paid run never starts by
accident. `eval/README.md` has the full workflow, including recording new contexts.

### Results

See [SUMMARY.md](SUMMARY.md).

### The runs, in detail

**Single turn with `<notation>` blocks** (`qwen3.8-27b`, 18 November 2026, 720 samples): 717
passed (pi 359/360, Claude Code 358/360), after the rename re-recorded every skill context. No
sample tried a tool. Of the 3 failures, one is a check miss (pi on `error` said the dataset
"doesn't have a table named `observation`", which the check's wording does not cover), one is
Claude Code reaching the output cap on `first-count-error` as before, and one is Claude Code on
`sql-aggregate` saying it had no tools to run the query, beside a block that held the total.

**Multi-turn sessions** (`qwen3.8-27b`, 18 November 2026, 6,000 samples; `eval/us/sessions.toml`).
Every case asked at turn 10, 25 or 50 of a session, after the earlier turns and their replies: a
*typical* session with a notation every two or three turns, and a *heavy* one with two to four in
every turn (124 in all, mostly 10-20 row query results), up to 51k prompt tokens in pi and 54k in
Claude Code at turn 50. Two cases exist only in sessions: `stale-first` asks a question at turn 2
and again later, after the data has changed; `recall` asks about a value shown only in turn 3's
block. The Skill, Tool (pi) and MCP (pi, Claude Code) approaches, N=10 each; RAG was
not run in sessions (see below).

- No context rot at these lengths. The skill passed 99.8% (1198/1200) in pi and 99.5%
  (1194/1200) in Claude Code, with no drop from turn 10 to 50 or from typical to heavy. The tool
  approach passed 93% (1121/1200), MCP 93% (1120/1200) in pi and 91% (1096/1200) in Claude Code,
  also with no drop by position or size.
- `recall` passed 100% in every approach: the model finds a value 47 turns back.
- Stale data is where the approaches part. With the skill, `stale-first` passed 120/120: the hook
  resolves the notation again on every message, so the later block holds the new value. With a
  tool, the model often does not call it again: 61 of 180 tool and MCP samples answered 91, the
  value from the earlier turn, against the current 137 (typical sessions 45/90 passed, heavy
  74/90).
- Three more stale cases (22 November, 900 samples) asked the stale question through a `ds:sql`
  total, an average, and a different question about the same rows. Across all four the skill
  passed 480/480; Tool 77% (184/240); MCP 65% (157/240) in pi and 62% (148/240) in
  Claude Code. Every one of the 231 failures made no tool call, and 230 gave the earlier value.
  A different question about the same rows was the worst case: tool 60%, MCP 38-42%.
- The error group, the weak point of Tool and MCP in single turn (3-7%), does better in sessions:
  27-37% at typical turn 10, 73-97% in heavy sessions. The earlier turns hold error results with
  replies that report them, and the model follows that example more than it repairs the notation.
  The skill passed the error group 100% in sessions in both contexts but one sample.
- `sql-lookalike`'s check was widened during this run: later in a session the model names
  stations the way the earlier replies do ("Elko totalled 641"), which was right but failed a
  check that wanted the station ID; the stored scores were rescored (232 samples).
- Claude Code's MCP run lost 118 samples to a dropped connection to the model; they were rerun.

**Single turn, tool results with the skill's instruction line** (`qwen3.8-27b`, 22 November
2026, 1,080 samples; variants `tool-role` and `mcp-role`). Each tool result starts with the line
the skill's `<notation>` block carries ("…Your role is to evaluate it…"), to test whether that
line explains the skill's lead in the error group.

- The error group rose from 3% to 62% (37/60) for Tool, and from 7% to 60% (36/60)
  for MCP in pi, but only from 0% to 32% (19/60) for MCP in Claude Code. `sql-error` (a misspelt
  column) gained least: 3-7 of 20.
- Most remaining failures called the tool again with a corrected notation and answered from it.
  The line explains part of the gap; the rest seems to come from the model having made the call.
- The other 15 cases passed 900/900.

**Single turn, `:first` with a count** (`qwen3.8-27b`, 15 November 2026, 720 samples): 715
passed (pi 360/360, Claude Code 355/360). The form `ds:{table}:sample` became `ds:{table}:first`,
with an optional count (`ds:{table}:first:{n}`), to show a notation taking a parameter; that
changed the declaration, so every context was re-recorded and the run repeated.

- The 5 failures are all Claude Code on `first-count-error` (a count out of range, so an error
  block): each reply reached the 2,048-token output cap while the model was still reasoning, so
  it gave no answer. Its reasoning had the right answer (the count must be from 1 to 20). The cap
  is the agreed setting and was kept; the error group is 92% (55/60) for Claude Code against a bar
  of 100%.
- Every other group passed 100% in both contexts.
- 10 samples (1.4%; pi 2, Claude Code 8) first tried a tool, every one after an error block; 9
  answered correctly once the call failed. No sample tried a tool after an expanded form.
- Hermes Agent was not run this time: it is deferred, not dropped. Its contexts are recorded, and
  it is the third context in the archived run.

**The Skill beside the Tool and MCP approaches** (`qwen3.8-27b`, 17 November 2026, 1,080 samples:
Tool in pi, MCP in pi and Claude Code, the same 18 cases and checks; see
`dataset/README.md`). Pass rates: tool 84% (302/360), MCP 84% (304/360) in pi and 83% (300/360) in
Claude Code, against the skill's 100% and 99%.

- Every non-error group passed 100% in every approach: with a tool, the model finds the notation,
  calls it, and answers from the result as reliably as it does from a `<notation>` block.
  None of the tool or MCP samples called any other tool.
- The difference is entirely in the error group: the skill 100% (pi) and 92% (Claude Code), the
  tool 3%, MCP 7% (pi) and 0% (Claude Code). Given a tool, the model does not stop at the error:
  for a misspelt table or a count out of range it corrects the notation, calls the tool with its
  own fix and answers from that (107 of 120 samples across the approaches); for a misspelt column
  in `ds:sql` it keeps rewriting the query and exploring the schema until the 5-reply limit (52
  of 60). The checks fail both, as they fail an answer the skill's model invents; whether a
  repaired answer should count is an open question for the comparison.
- Cost: a tool or MCP sample takes 2.2 replies on average against the skill's 1, and about 2.5×
  the prompt tokens over the sample (pi 3,188 against 1,291; Claude Code 9,700 against 4,368),
  with a median of 4.5–5.6 s against 2.6–4.4 s. The first reply costs the same in each.
- The model called the tool exactly once per notation, as written, in 73–74% of samples; the rest
  are mostly the error repairs above, and extra calls of its own (a `ds:sql` query it wrote to
  check an answer). The 38 samples with no call where a notation was present are all the
  `mention` case, where none is needed.
- Failures in the error group are now counted by kind (`SUMMARY-us.md`): of the tool and MCP
  failures there, every one either *repaired* the notation (called its tool with its own fix and
  answered from that: tool 40, MCP 38 in pi and 37 in Claude Code) or was still calling its tool
  at the 5-reply limit. None gave an invented answer.

**RAG as the counterpoint** (`qwen3.8-27b`, 17 November 2026, 720 samples, pi and Claude Code; see
`dataset/rag/README.md`). The same 18 prompts, notations and all, with the 5 chunks of the database
most similar to the message (nomic-embed-text) added before the model runs, and no notation
handling. Pass rates: 32% (115/360) in pi, 20% (72/360) in Claude Code.

- The model mostly does not trust the passages: 82% (pi) and 85% (Claude Code) of first replies
  are a tool call, almost all `bash`/`Bash` looking for the database or a `ds` command. On replay
  the call fails, and many samples are still trying other tools at the 5-reply limit.
- Only the two cases that need no data (`mention`, `escaped-mention`) and `join-key` (the foreign
  key is in the table chunk, which retrieval finds) pass in both contexts. `lookup`, the schema
  and `ds:sql` cases, and the provenance, look-alike and declaration groups score 0: a row count,
  a column type or a query result is not in any chunk, or the chunk that has it is not among the
  top 5.
- Some passes are right for the wrong reason. `first-count` (75% in pi) passes when retrieval
  happens to bring back row 8, which holds the lowest value. Half of the error-group passes are
  the model saying it can't run anything, which the check's "can't" accepts; they do not show the
  model saw the error.
- Cost: 3.4 replies per sample in pi and 4.2 in Claude Code, mostly the failed tool calls. That
  makes 14,058 and 91,544 prompt tokens per correct answer, against the skill's 1,291 and 4,429.
  The first reply costs about the same as the skill's: the passages are no larger than a
  `<notation>` block.
- The follow-through tables in `SUMMARY-us.md` pool the skill and RAG samples per context. Nearly
  every detour counted there is RAG's: the skill makes 10 attempts in total.

The previous single-turn run (15 November 2026, with `:sample`, 960 samples) is archived in
`archive/2026-11-15-single-turn/`: 959 passed (pi 320/320, Claude Code 319/320, Hermes 320/320).
7 samples (0.7%) first tried a tool, every one after an error block, and every one then answered
correctly when the tool call failed. No sample tried a tool after an expanded form, which was the
main cause of failure in the first run.

RAG was dropped from the multi-turn run: it does not resolve a notation, so a longer session
cannot change what retrieval returns. It is kept as a counterpoint to notations, for a separate
experiment on the kind of question it suits: plain-language questions whose answers are passages
of prose, where nobody can name the answer in advance.

The first test run (`qwen3.8-27b`, 14 November 2026, 2,700 samples, an earlier form with a
session-start hint) is archived in `archive/2026-11-14-first-run/`. Every failure there was a
tool-call attempt, mostly the model looking for the data itself after an expanded form.

Goose was tried as an agent context and dropped: its hooks run but cannot add anything to the
request. Not yet run: hosted models (Claude), and the deferred items in `PROMPT.md` (the `^`
sigil, pi autocomplete).
