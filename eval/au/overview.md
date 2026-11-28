## Overview

Written by hand (28 November 2026) from the generated tables below, which are the source for
every Australian number. `eval/summarise.py --dataset au` puts this file at the top of
SUMMARY-au.md. The US numbers are from `SUMMARY.md`.

The same eval as `SUMMARY.md`, run again on a second dataset: four Australian weather stations
over February 2026 (Alice Springs, Brisbane, Sydney Airport and Melbourne Airport; see
`data/README.md`) instead of four US stations over February 2019. The cases, the four approaches,
the harnesses, the model (qwen3.8-27b, the same digest) and the settings are the same. The
cases are the US cases one for one, on this fixture's values (`eval/au/cases.toml`). It asks
whether the US results hold on data the model has even less chance of having seen.

### Results (qwen3.8-27b, pass rate)

Where a cell gives a range, the two ends are pi and Claude Code. Each cell is Australia, then
the US in brackets.

| | Single turn | Error cases | Sessions | Stale | Recall |
|---|---|---|---|---|---|
| **Skill** | 99.2–99.4% (99.4–99.7%) | 97–98% (98%) | 99.5–99.6% (99.5–99.8%) | 100% (100%) | 100% (100%) |
| **Tool** | 86% (84%) | 15% (3%) | 93% (93%) | 77% (77%) | 100% (100%) |
| **MCP** | 85% (83–84%) | 12% (0–7%) | 93–94% (91–93%) | 68–70% (62–65%) | 100% (100%) |
| **RAG** | 22–29% (20–32%) | – | not run | not run | not run |

With the Skill's instruction line on each tool result, the error cases rise to 67% for Tool
(US 62%) and 65% for MCP in pi (US 60%), but only 40% for MCP in Claude Code (US 32%).

1. **The US results hold.** Every approach lands within a few points of its US score, in every
   eval, and the order of the approaches is the same.
2. **Single turn:** Tool and MCP pass the non-error cases (300/300 each in pi, 298/300 for MCP
   in Claude Code); all of their shortfall is again in the error cases, where the model repairs
   the bad notation instead of reporting it. The Skill reports the error (97–98%).
3. **Sessions:** no context rot up to turn 50 of a heavy session, in any approach.
4. **Stale:** with a tool, the model again reuses the earlier result instead of calling the tool
   again. Every one of the 206 failures made no tool call. A different question about the same
   rows is again the worst case. The Skill resolves fresh on every message (480/480).
5. **Recall:** every approach finds the value 47 turns back.
6. **RAG** is again a counterpoint, not a competitor.

The error cases are the one place the two datasets differ by more than a few points: Tool and
MCP report the error a little more often here (12–15% against 0–7%), still far below the Skill.
