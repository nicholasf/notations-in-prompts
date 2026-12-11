# Development Log

Append-only human changelog. One entry per task outcome — completed, deprecated, or
failed. Task files (tasks/) are the spec; this is the running record of what actually
happened. Written when there is something to say; never parsed back.

## 2026-11-14 — Scaffold and plan (completed)
- Scaffold committed: PROMPT.md (the plan, renamed from AGENTS.md), README.md,
  models.example.toml, pyproject.toml.
- Decisions recorded in PROMPT.md: the skill is `dataset-skill` (`name: dataset`), key `ds`;
  notations are written without the `^` sigil (sigil, pi autocomplete and a bare-`ds` listing
  deferred); a stricter notation finder than topology's; skill and dataset kept apart, enforced
  by a guard test; layout `dataset-skill/`, `data/`, `eval/`.
- Programme task and eight sub-tasks created in tasks/pending/. PR #1. Docs only.

## 2026-11-14 — Refresh README (completed)
- README.md brought up to date: no sigil, `skill="dataset"`, the new layout, a table of
  notations. PR #2. Docs only.

## 2026-11-14 — Build the NOAA GHCN-Daily fixture

- data/build.py fetches and validates four US NWS stations for Feb 2019 from GHCN-Daily into a committed, hashed raw slice, and builds ghcn.sqlite and ghcn-counterfactual.sqlite from it deterministically. Units are SQL comments in CREATE TABLE. Traces stored as 0. Source files are rewritten daily by NCEI, so the raw slice is hashed instead of the download.

## 2026-11-14 — dataset-skill resolver and SKILL.md

- dataset-skill: Backend protocol (list_handles, expand, suggest), a read-only SQLiteBackend (table/view description, schema with CREATE TABLE comments, 5-row sample, difflib suggestions), the strict notation finder, and expanded forms in topology's format with an optional <instruction> element. SKILL.md declares name dataset, key ds. A guard test keeps the skill free of references to the fixture and the eval.

## 2026-11-14 — Fix the programme's sub-task index
- A sed edit while completing the fixture task wrongly marked the cases and full-runs tasks
  done (and pointed them at completed/), and ticked the resolver task early; it reached main
  in PR #4. Restored. tests/test_task_index.py now checks every index entry against the task
  file's path and status, and fails on the broken index.

## 2026-11-14 — Hooks for Claude Code and pi

- dataset_skill.hooks: session-start (the one-line notation hint) and prompt (expanded forms) entry points via python -m dataset_skill hook, in text and Claude Code JSON formats. DATASET_SKILL_DB selects the database; DATASET_SKILL_HINT and DATASET_SKILL_INSTRUCTION switch the two eval variants. An unusable database becomes an <error> per notation; other failures exit 0 silently. Adapters: Claude Code settings.example.json and a pi extension (expansion only). SQLiteBackend now rejects non-database files on open. Real-harness delivery is verified in the harness task.

## 2026-11-14 — Stub provider, recorder and personal-details scan

- eval/harness: stub_model.py (from topology's feature/prefix-cache-harness), record.py (real pi or Claude Code, headless, in a throwaway world under /tmp with its own HOME and config; checks the hint and expanded forms land in the messages; replaces the world, repo and real home paths with fixed placeholders; writes request + provenance; scans and deletes on findings) and scan_personal.py (home dir, username, hostname, emails, secrets, plus gitignored scan.local.toml terms). Found and fixed: pi -p waits on inherited stdin; pi names its own install path under HOME in its system prompt. Verified: pi and Claude Code recordings, identical prompts give identical body hashes, all scan clean, no installed skills leak into Claude Code's context.

## 2026-11-14 — Cases, bare contexts and scorer

- eval/cases.toml: 8 cases (lookup, schema-units, sample, counterfactual, two-notations, join-key, error, mention) x 4 variants (hint and instruction on/off), checks against planted values. casebook.py loads and validates it; score.py scores answers; bare.py generates the 32 bare contexts with dataset-skill's own hint and blocks (--check for CI); provenance.py holds the shared hashes. Fixed task 1's counterfactual: it changed a row no notation shows, so it moved to Elko 2019-02-02 prcp 91 -> 137, inside the sample. Merged without the user's review of cases.toml, at their request; they review later.

## 2026-11-14 — run.py and SUMMARY.md generator

- eval/run.py replays bare, pi and claude-code contexts (neutral, OpenAI and Anthropic formats, converted to chat messages) against models from gitignored models.toml: ollama (native /api/chat with num_ctx), openai-compatible and anthropic. Pins Ollama digests and refuses mismatches, refuses edited contexts and ones that may not fit num_ctx, records a full context window as an error, needs --max-requests for paid providers, strips tools unless --tools, seeds samples by index and resumes. Never records endpoints. summarise.py writes SUMMARY.md (per model+digest: context x variant, then case x variant), errors counted apart; --check for CI. End-to-end: qwen3.8-27b on bare contexts, 8/8 passed; qwen3-coder:30b's host was unreachable, so qwen3.8-27b substitutes for it.

## 2026-11-14 — Record pi and claude-code contexts

- All 32 cells recorded through pi 1.5.0 and Claude Code 2.1.325 with record.py --all, committed verbatim (decision: full request bodies; the hash is the ID). Recordings are deterministic: Claude Code's per-run metadata.user_id is zeroed and its dash-mangled project paths are anonymised too. All 64 scan clean. Replay found that Qwen's chat template rejects a system message after the start, which is where Claude Code puts hook output, so run.py now sends late system messages as user messages for every model (recorded per sample as 'conversion'), and flags attempted tool calls, real or written as text. Two results lines caused by the template bug were removed. Early finding: in agent contexts qwen3.8-27b answers the error case by trying a tool call.

## 2026-11-14 — Full runs, SUMMARY.md and public CI

- Full N=20 run of qwen3.8-27b over every context, case and variant (1,920 samples, no errors), committed with SUMMARY.md. Scope changed by the user: qwen3.8-27b only; qwen3-coder:30b stopped part-way and not committed; qwen2.5-coder:32b not run; no Claude runs. The error case's check missed curly apostrophes; fixed, and eval/rescore.py re-scores stored answers (13 samples changed to pass). SUMMARY.md now labels its axes, explains the terms, splits failures by kind and reports time per sample. CI also checks stored scores against cases.toml.

## 2026-11-14 — ds:sql notation: run a read-only SELECT

- ds:sql notation: a SELECT in backticks straight after ds:sql, run read-only (mode=ro connection plus an authorizer allowing only reads), at most 20 rows, stopped after 2 s; writes, ATTACH, PRAGMA, a second statement, load_extension, bad SQL and runaway queries give error blocks; sql is reserved. SKILL.md front matter description, Notation section, skill README and the session hint name ds:sql. Cases can list their variants; 5 ds:sql cases (filter, aggregate, counterfactual, error, look-alike) in hint+instruction only. Hint change re-recorded 48 contexts (only the hint line changed); SUMMARY.md reports samples from earlier context versions apart. qwen3.8-27b, hint+instruction, all 13 cases, N=20: bare 260/260, pi 258/260, claude-code 256/260; every ds:sql expanded-form case passed in every context; all 6 failures are tool-call attempts after an error block (pi sql-error 2, claude-code error 4).

## 2026-11-15 — Brace placeholders in notation forms

- Notation forms use brace placeholders (ds:{table}, ds:sql`{select}`) everywhere, recorded in a new AGENTS.md; the hint and the malformed-handle error now say {table}. 21 hint-bearing bare contexts regenerated and the same 21 cells re-recorded through pi and Claude Code (only the hint text changed). README: ds:sql row, AGENTS.md, status rewritten around the instruction variant.

## 2026-11-15 — Tool-call attempts always fail and are reported by motive

- A tool-call attempt (a real call, one written as text, or the model writing its own <skill-notation> block) always fails, as its own kind. 42 stored tool-call attempts had been scored as passes; re-scored (the only pass flips). New eval/toolcalls.py: detection, tools named, motive from the end of the reasoning (imitated the hook, calling the notation as a tool, looking for the data itself, verifying the expanded form, other), whether the answer was already in the reasoning. SUMMARY.md has a tool-call section per model (rate by context and variant, motive by situation, tools named, by case, one example per motive). README status corrected: in instruction every failure is a tool-call attempt (pi 16%, claude-code 24% of samples), mostly looking for the data itself.

## 2026-11-15 — Archive the first test run and start results from scratch

- The 2026-11-14 qwen3.8-27b run (2,700 samples) is archived, self-contained, in archive/2026-11-14-first-run/: results, the contexts and cases.toml as they stood, the generated SUMMARY.md and a README. results/ is empty and SUMMARY.md has no results; README status points at the archive.

## 2026-11-15 — Tool-call follow-through replay

- run.py --follow-through: after a tool-call attempt the harness's own failure goes back as a tool message and the model carries on, at most 5 replies; every step kept, scored on the last reply. Wording recorded by record.py --tool-failures with tools disabled: pi 'Tool {tool} not found'; Claude Code '<tool_use_error>Error: No such tool available: {tool}. {tool} is disabled for this session, in subagents as well as here.</tool_use_error>' for its own tools and without the second sentence for unknown names. The stub plays scripted replies and tool calls. SUMMARY.md reports recovery, cost and persistence. Smoke run on qwen3.8-27b (pi, sample, instruction, 3 samples, scratchpad only): one sample called bash, then read, then answered 91 from the expanded form.

## 2026-11-15 — Hermes as a third agent context

- Hermes Agent 0.19.0 is a third agent context. dataset-skill: --format hermes (pre_llm_call JSON in, {"context": ...} out; session-start prints on the first turn only), hooks/hermes/hook.sh and config.example.yaml. record.py --harness hermes (custom provider at the stub, hooks auto-accepted); all 37 cells recorded: Hermes appends the hint and blocks to the user's own message, not a later one. Tool failures recorded with -t homeassistant (no tools): 'Tool {tool} does not exist. Available tools:' for built-in and unknown names alike. Goose 1.59.0 dropped: its hooks run but their output never reaches the request. Smoke replay on qwen3.8-27b (hermes, lookup and sample, instruction, 3 samples each, follow-through, scratchpad only): lookup 3/3; sample 2/3, every sample called tools first (tool_search, search_files, shell).

## 2026-11-15 — Re-record hermes contexts with an installed Hermes

- Hermes Agent 0.19.0 installed on this machine (uv tool install). All 37 hermes cells re-recorded through it; each differs from the first recording only in Hermes's 'Python toolchain' system-prompt line (python3=3.14.7, the machine's own, rather than the scratch venv's 3.12.15). Tool-failure wording unchanged.

## 2026-11-15 — Notation-key declaration at session start

- The session-start hook emits a <skill-notation-key skill key> declaration generated from SKILL.md front matter: each form is a metadata entry keyed by its pattern, valued by its description (metadata stays a string-to-string map, as the Agent Skills spec requires). DATASET_SKILL_DECLARATION described|patterns|off. Every <skill-notation> block carries key=. DATASET_SKILL_INSTRUCTION off|link|role; role: 'This is the data ds:… in the user's message refers to, already looked up. Your role is to evaluate it: answer from it. There is nothing more to fetch.' (error blocks: '… was looked up and could not be resolved. Your role is to evaluate this: say so, and do not guess what it refers to. There is nothing more to fetch.'). The hint (session_hint, DATASET_SKILL_HINT), bare.py, the bare contexts and their CI step are gone. Variants are f1-f6 (declaration off/described x instruction off/link/role). record.py checks the declaration and key= blocks. The recorded contexts are removed (stale); eval tests build synthetic contexts with the skill. SUMMARY.md gains a context-cost table (mean prompt tokens per variant).

## 2026-11-15 — Case changes for Phase 1

- sample and counterfactual reworded ('Among the rows ds:observations:sample shows, what is the highest prcp value?'); the old wording kept as sample-scope. Error check: the bare word observations dropped; not a valid, (isn't|not) in the dataset, closest (match|suggestion) added. On the archived run's 300 error samples it keeps all 211 answers without a tool call passing; tool-call attempts passing the positive check fall from 34 to 14 of 89. Every case has a group, validated; SUMMARY.md reports pass rate by group. New declaration-read case (no notation; only the declaration names ds:{table}:schema). 15 cases x 6 variants = 90 cells. eval/README.md has the Phase 1 command.

## 2026-11-15 — Record the Phase 1 contexts

- 270 contexts recorded (15 cases x 6 variants x pi 1.5.0, Claude Code 2.1.325, Hermes Agent 0.19.0), none failed; each checked to carry the declaration with descriptions exactly in f4-f6, the instruction wording its variant names, and a key= block in every case but declaration-read; scan_personal clean; 13 MB. Placement: pi puts the declaration and blocks in the hook message after the prompt; Claude Code in one later message (SessionStart text, ~9.7 KB of its own text, then the UserPromptSubmit block); Hermes appended to the user's message. Smoke replay on qwen3.8-27b (sample and declaration-read, every variant and context, 1 sample each, follow-through, scratchpad only): declaration-read failed in f1-f3 and passed in f4-f6 in every context; sample passed in all 18. The declaration costs about 190 prompt tokens; the instruction line about 13 (link) or 23 (role) per block. README status rewritten for Phase 1.

## 2026-11-15 — Test one approach only

- One approach is tested: the <skill-notation-key> declaration at session start (with descriptions) and, in every block, the instruction line stating the link and the evaluator role. cases.toml has it as its one variant, approach. The 45 recordings of that form are kept, renamed, with only provenance.variant changed (bodies and hashes unchanged); the other 225 deleted. SUMMARY.md shows one column for the approach. README and eval/README describe one approach and the single-turn command (900 samples). The five cut-down forms are noted in the local TODO.md for later.

## 2026-11-15 — Escaped notations are mentions

- A backslash straight before the key (\ds:stations:sample) makes a notation a mention: the hook adds no block or error, and an escaped ds:sql's query is not scanned. It already held by accident (a notation must follow whitespace or an opening delimiter); now named (ESCAPE), documented and tested. Found while testing: ds:sql with a placeholder in its backticks was being run as SQL (an error block); a lone placeholder is now a documented form, like ds:{table}. Documented in SKILL.md, the skill README, README and AGENTS.md. New eval case escaped-mention (group ignore), recorded through pi, Claude Code and Hermes: the declaration and no block. record.py found no request for a prompt with a backslash (it compared unescaped text with JSON); fixed.

## 2026-11-15 — Single-turn run of the approach

- qwen3.8-27b, the approach, 16 cases x 3 contexts x 20 = 960 samples with follow-through, 15 Nov 2026 12:48-14:00 UTC+11 (about 75 min, 4.7 s a sample). 959 passed: pi 320/320, Claude Code 319/320, Hermes 320/320; every case group at 100% in every context but error in Claude Code (39/40). The one failure: Claude Code error #19 used all 2,048 output tokens reasoning and gave no answer. Tool-call attempts: 7 (0.7%), all after an error block (error, sql-error); with follow-through every one then answered and passed. None after an expanded form. Three samples first scored as failures were correct answers that two checks misread: the invented-row-count check matched 'first 5 rows' quoted from the declaration (error), and the swapped-totals check matched 'USW00024128 (641 vs 427' (sql-lookalike); both checks tightened (no archived score changes), re-scored. summarise.py fixed: the tool-call section read the last reply of a follow-through sample, so recovered attempts showed as none; it now counts the first attempting step. Rates near 0 and 100 keep a decimal. README status and a superseded note on PROMPT.md.

## 2026-11-15 — Rename :sample to :first with an optional count

- ds:{table}:sample became ds:{table}:first with an optional count ds:{table}:first:{n} (1-20, default 5); first-count and first-count-error cases added (18 cases); every context re-recorded; Hermes stopped downloading tirith on every start. Single-turn run, qwen3.8-27b N=20 with follow-through, pi and Claude Code only (Hermes deferred by the user): 715/720 passed (pi 360/360, Claude Code 355/360). The 5 failures (Claude Code first-count-error) reached the 2,048-token output cap while reasoning; the cap was kept and SUMMARY.md reports them as their own kind. Checks on negative values now accept the Unicode minus (4 answers rescored to pass). Tool-call attempts 10/720 (1.4%), all after an error block.

## 2026-11-17 — sqlite tool pattern

- sqlite/tool: sqlite_resolve(notation), its definition (name, description listing the forms and when to call it, JSON Schema parameters), its own notation reader and SQLite resolver (copied, not shared), resolve() returning Result(ok, text) with suggestions written as notations, CLI resolve|definition, and a pi extension that registers the tool from the definition and runs the CLI on each call (error results flagged isError). Plain-text results. Checked in pi 1.5.0 against the stub: only sqlite_resolve declared, tool results returned for a resolved and an unknown notation. eval/tests/test_pattern_parity.py checks the tool returns the skill's expanded form for every notation in the cases.

## 2026-11-17 — sqlite MCP pattern

- sqlite/mcp: an MCP server (official MCP Python SDK, mcp==2.3.0 where FastMCP is renamed MCPServer) named sqlite with one tool, sqlite_resolve, whose description is the same as the tool pattern's, plus server instructions. Its own notation reader, resolver and resolve(); errors returned as CallToolResult(isError) with the reason as text. Configs for pi (exposure direct; pi's default codemode exposure would not declare the tool) and Claude Code. Checked in pi 1.5.0 and Claude Code 2.1.325 against the stub: both declare mcp__sqlite__sqlite_resolve and send its results back (Claude Code also declares a DeferredToolPlaceholder). Tests: in-process and stdio client tests (need the SDK; skipped in the root venv), notation, resolve, separation; parity test covers mcp.

## 2026-11-17 — Eval support for the tool and MCP patterns

- Variants carry a pattern (skill, tool, mcp) and the harnesses they run in. The recorder installs the tool extension or the MCP server (pi with direct exposure; Claude Code with ENABLE_TOOL_SEARCH=false) and checks the tool is declared and nothing added. The replay keeps only the pattern's tool and answers each call with that pattern's own resolver, recording calls and the notations in the prompt. SUMMARY.md gains a pattern section (calls per sample, called as specified, calls with nothing to resolve, whole-sample cost). 54 contexts recorded; MCP differences between pi and Claude Code written up in sqlite/mcp/README.md. Error check also accepts 'no such table'.

## 2026-11-17 — Single-turn run of the tool and MCP patterns

- 1,080 samples, N=20 per cell, qwen3.8-27b: tool 302/360 (pi), MCP 304/360 (pi) and 300/360 (Claude Code). Every non-error group 100%; the error group 0-7%, because given a tool the model repairs the notation and answers from its own fix, or keeps exploring to the 5-reply limit (sql-error). 2.2 replies and ~2.5x prompt tokens per sample against the skill. Follow-through was not needed: no sample called any other tool. rescore.py fixed to keep calls to the pattern's tool apart from attempts; summarise puts the patterns beside the skill run of the same model.

## 2026-11-17 — sqlite RAG pattern

- sqlite/rag: chunks (one per table, one per row), nomic-embed-text embeddings through Ollama with task prefixes, a JSON index (rounded, one chunk per line, model digest checked on query), cosine top 5, a <retrieved-context> block; pi extension and Claude Code UserPromptSubmit hook; standard library only, no code shared. nomic-embed-text pulled on the local Ollama machine; indexes of both fixture databases committed under data/. Checked by hand on six case prompts and in pi and Claude Code against the stub.

## 2026-11-17 — Eval support and single-turn run of the RAG pattern

- RAG pattern in the eval: recorded through pi and Claude Code (36 contexts, retrieval at record time), replayed like the skill; summary adds prompt tokens per correct answer and a repaired failure kind for tool/MCP. Single-turn run N=20: pi 32% (115/360), Claude Code 20% (72/360); 82-85% of first replies are bash calls looking for the data.

## 2026-11-17 — RAG pattern

- RAG built as the contrast pattern (sqlite/rag) and run single-turn: pi 32%, Claude Code 20%, against the skill's 100%/99%.

## 2026-11-17 — Rename sqlite/ to dataset/ and move the skill to dataset/skill

- sqlite/ renamed dataset/; dataset-skill/ moved to dataset/skill/ (hooks/ renamed harnesses/). Model-visible names and Python packages unchanged (dataset_skill, sqlite_tool, sqlite_mcp, sqlite_rag); the installed skill's home stays ~/.agents/skills/dataset-skill. Separation tests for tool, MCP and RAG also forbid 'dataset/skill'. Re-recorded lookup in every pattern and harness: pi (skill, tool, MCP, RAG) and Claude Code RAG hashes identical; Claude Code skill and MCP differ only by Claude Code's own update (2.1.325 to 2.1.326) and the date, nothing from the rename; committed contexts kept.

## 2026-11-17 — Tool and MCP patterns

- Tool and MCP patterns built, recorded and run single-turn beside the skill; the patterns now live under dataset/ (skill, tool, mcp, rag).

## 2026-11-18 — Multi-turn contexts for qwen3.8-27b (deprecated)

- Superseded: multi-turn now covers every pattern and two kinds of session (typical and heavy)

## 2026-11-18 — Salvage the multi-turn branch onto main

- Ported sessions.toml, casebook sessions, the session recorder (record.py --sessions), stub reply functions, run.py --turns/--num-ctx and the summary's turn-position section from feature/multi-turn onto main; merged with the pattern support (group keys now carry the session flag). Old recordings not carried over. A turn-10 lookup session records in pi 1.5.0 and Claude Code 2.1.326; the declaration is in the request once (SessionStart does not re-fire in Claude Code's stream-json session).

## 2026-11-18 — Typical and heavy session scripts and the recall case

- Two scripts in sessions.toml: typical (the existing 49 turns) and heavy (generated by eval/harness/heavy_script.py: 2-3 notations every turn, 7-14 day ds:sql windows chosen so no scored value shows, replies computed from the data; 124 notations). [[insert]] generalises stale and adds recall (value 130 at turn 3, asked later without the notation; the reply names the day only). Recall source fixed at turn 3. Heavy turn 50 measured with qwen: skill 52k (pi) / 55k (Claude Code) prompt tokens, tool 42k, MCP 45k, RAG 35k.

## 2026-11-18 — Pattern support in sessions

- Earlier turns of tool and MCP sessions: the stub calls the pattern's tool once per notation (own call and message ids, since Claude Code merges responses sharing a message id) and the real resolver answers; the recorder checks the count of results. Claude Code sessions get the setup's MCP config, --allowedTools for the resolver, and a watchdog. RAG retrieves on every turn; a stale RAG session swaps the index with the database. run.py keeps tool calls and results in a recorded history on replay (they were dropped as non-text). qwen3.8-27b at num_ctx 65536 is 100% on the GPU.

## 2026-11-18 — Record the multi-turn contexts

- 840 session contexts recorded (pi 480: skill, tool, MCP, RAG; Claude Code 360: skill, MCP, RAG), pi 1.5.0 and Claude Code 2.1.326, no failures, scanned.

## 2026-11-22 — Run and report the multi-turn sessions

- Ran skill, tool and MCP sessions (typical and heavy, turns 10/25/50, N=10; 6,000 samples) and the skill single turn with <notation> blocks (720). No context rot; stale data separates the patterns. RAG dropped from sessions. sql-lookalike check widened and results rescored. README Status and SUMMARY.md updated.

## 2026-11-22 — Multi-turn sessions across the patterns: typical and heavy

- All sub-tasks done: 840 session contexts recorded; skill, tool and MCP run in typical and heavy sessions at turns 10/25/50 (RAG dropped after single turn). No context rot; stale data separates the skill from tool and MCP.

## 2026-12-12 — Record raw request examples from pi and Claude Code

- stub_model.py saves each request byte for byte; record.py --raw-out writes it with only the home directory replaced (/home/REDACTED-HOME-DIRECTORY, Content-Length corrected) plus a .pretty.http copy. Raw requests for 'Give me the average precipitation in ds:observations:first:7' (skill, au) committed for pi and Claude Code in eval/au/raw-requests/ (PRs #47, #48).
