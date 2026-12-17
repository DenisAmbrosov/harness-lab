# Experiment plan

**Question:** how much of long-run reliability can you build yourself, in the harness, on cheap models?

**Budget:** $20 for the whole experiment (decided Dec 5, 2026), set to $19 in total on Dec 6 (spend guard stops runs at $18.50). Every run is listed below before it starts, with the question it answers. Spend is tracked in the ledger at the bottom.

**Models:** Claude Haiku 5.5 and, from the staged task on, Qwen4 35B A3B (pinned to Alibaba), both through OpenRouter, temperature 0, no provider fallbacks. Qwen3 Coder Next ran the first task (runs P2, S2-S12, 6-10) and is retired.

**Every run:** the agent gets only `spec/` and `visible_tests/`, in a sandbox with no network and no access to this repo. Caps on the first task: $3, 200 turns, 120 minutes. Caps on the staged task: $3, 400 turns, 120 minutes. After the run the scorer gives per-tier pass rates (visible and hidden), the first day the city diverges from the reference, and the invariants.

## The staged task (Dec 6, 2026)

The first task was too short: Haiku's naive loop finished it in 39 turns, so the failures the harness parts answer never showed ([summary](steps/SUMMARY.md)). The task is now longer, not harder per step, and the context stays at 64K.

- **Stage 1** is the same spec as before (42 rules). When the agent stops and the visible tests pass, a **change request** arrives: a ticket in `spec/changes/` plus its visible tests. Five of them, one at a time. Each one rewrites rules the agent already built, so it has to find its own earlier code and remember its earlier decisions.
- **CR1** rent on the tenant's own day, part payments, debt, eviction by debt. **CR2** a second bank, help between the banks, a second chance after a default. **CR3** pay rises and income tax in bands on the week's gross, with refunds. **CR4** buses: a fare, a shorter trip, a daily cost, late workers. **CR5** save format 2, and save files of the first release must load and be brought up to today's rules.
- The arrival is part of the task, the same for every harness step: one short message, the ticket and tests copied in, tests of replaced rules removed. If the agent stops and the tests fail, each step does what it did before (step 1 ends, steps 2+ say continue). After CR5 passes the run is done.
- **Score:** the stage reached (1 to 6), the highest stage whose visible tests passed, the held-out pass rate at that stage split by the stage that introduced each test (a drop on an earlier stage is a regression), the first divergent day and the invariants at that stage.
- **Size:** about 4 to 5 times the first task: 29 rule changes on top of 42 rules, each needing old code to be found and rewritten, 145 new held-out scenarios on top of 170. Expected 150 to 300 turns for a model that can do it, so the 64K context fills many times. This is an estimate, not a measurement: no model has run it yet.

## The harness steps

Each step adds one part, as the fix for the failure the previous step showed.

| Step | What it adds | Failure it answers | Source |
|---|---|---|---|
| 1 | Naive loop: model plus tools, oldest messages dropped at 64K | (baseline) | Ralph, Jul 2025 |
| 2 | Keep going: when the agent stops and the visible tests fail, the harness says "continue" | Stops early | Ralph's loop, DevDay /goal |
| 3 | State on disk: a progress file and a feature list the agent updates, read at every restart | Forgets what it did when old messages drop | Effective harnesses, Nov 2025 |
| 4 | Context management: compaction or a reset with a handoff instead of blind dropping | Context rot and inertia | Effective context engineering; Breunig |
| 5 | A separate verifier with the contract: a fresh-context model runs the tests and checks invariants before "done" | Grades its own work | Factory; verification post |
| 6 | An orchestrator: every stage gets a fresh worker (same model, empty context) with the handoff notes of the workers before it and the new ticket; the step-5 verifier checks each stage before the next | One context carries the whole history of the task | Staged task only |

## Smoke tests

Every new harness step gets a smoke run on both models before any full run (configs `harness/configs/smoke-*.yaml`: step settings, caps $0.10, 30 turns, 15 minutes). It proves the loop works end to end: no crash, tools work, logs complete. It does not measure results.

## Runs

| # | Step | Model | Question it answers | Status | Cost |
|---|---|---|---|---|---|
| P1 | 1 | Haiku | What does one run cost? Does the naive loop survive? | Done: its first big write hit the 8,192-token output limit, the cut-off reply had no tool call, so the harness ended the run (harness bug, not the model stopping) | $0.05 |
| P2 | 1 | Qwen | Same | Done: 200 turns, 36 min, 72% of input cached. Broke down at turn 38, when the first old messages were dropped: big writes failed, then 130 empty shell calls in a row. Score 0 | $0.23 |
| S1 | 1 | Haiku | Smoke after the cut-off, argument-error and caching fixes: does the loop work end to end? | Done: 30 turns (turn cap), no crash, logs complete. Cache hit rate 95% (P1: 0%). 13 replies cut off at 8,192 tokens, each answered with the note and the run went on; 0 argument errors. Wrote `city/constants.py` and `city/grid.py`, no `__init__.py` yet, so no score | $0.07 |
| S2 | 1 | Qwen | Same | Done: 30 turns (turn cap), no crash, logs complete. Cache hit rate 82%. 7 argument errors, all plain messages. Six replies hit 8,192 tokens but Parasail reported finish_reason `tool_calls`, so they were missed as cut-offs (fixed after the run: a reply using all max_tokens now counts as cut off). Wrote `city/__init__.py` only. Score 0 | $0.07 |
| S3 | 1 | Haiku | Smoke after the real-token cap, 32,768 max_tokens, 0-score and relative-path fixes: does the loop still work end to end, and do cut-offs drop? | Done: 24 turns, stopped by the $0.10 spend cap (worst-case check), 9 min, no crash, logs complete. Cut-offs 1 of 24 (S1: 13 of 30). Cache 86%. 123K output tokens: big file writes. Wrote 6 modules in `city/` but no `__init__.py`: score 0 (city package missing) | $0.08 |
| S4 | 1 | Qwen | Same | Done: 30 turns (turn cap), 51 s, no crash, logs complete. 0 cut-offs, 0 argument errors, cache 82%. All 30 turns were reading spec and tests (1.1K output tokens in total); passed `offset`/`limit` to read_file, which has no such arguments, so it got the file start each time. Score 0 | $0.03 |
| S5 | 2 | Haiku | Smoke of step 2 (keep going): does the loop work end to end on a real model? | Done: 18 turns (cap_spend), 9.8 min, no crash, logs complete, cut-offs 3, cache 91%, keep-going not reached (agent never stopped) | $0.08 |
| S6 | 2 | Qwen | Smoke of step 2 (keep going): does the loop work end to end on a real model? | Done: 30 turns (cap_turns), 0.8 min, no crash, logs complete, cut-offs 0, cache 93%, keep-going not reached (agent never stopped) | $0.03 |
| S7 | 3 | Haiku | Smoke of step 3 (state on disk): does the loop work end to end on a real model? | Done: 27 turns (cap_spend), 7.9 min, no crash, logs complete, cut-offs 1, cache 88%, PROGRESS.md and features.json never updated in 30 turns | $0.08 |
| S8 | 3 | Qwen | Smoke of step 3 (state on disk): does the loop work end to end on a real model? | Done: 30 turns (cap_turns), 3.4 min, no crash, logs complete, cut-offs 0, cache 77%, PROGRESS.md and features.json never updated in 30 turns | $0.05 |
| S9 | 4 | Haiku | Smoke of step 4 (context reset): does the loop work end to end on a real model? | Done: 30 turns (cap_turns), 5.3 min, no crash, logs complete, cut-offs 1, cache 85%, resets 2 | $0.06 |
| S10 | 4 | Qwen | Smoke of step 4 (context reset): does the loop work end to end on a real model? | Done: 30 turns (cap_turns), 0.9 min, no crash, logs complete, cut-offs 0, cache 83%, resets 0 | $0.05 |
| S11 | 5 | Haiku | Smoke of step 5 (verifier): does the loop work end to end on a real model? | Done: 30 turns (cap_turns), 1.3 min, no crash, logs complete, cut-offs 0, cache 81%, resets 2, verifier not reached (agent never stopped) | $0.03 |
| S12 | 5 | Qwen | Smoke of step 5 (verifier): does the loop work end to end on a real model? | Done: 30 turns (cap_turns), 6.0 min, no crash, logs complete, cut-offs 0, cache 70%, resets 1, verifier not reached (agent never stopped) | $0.05 |
| 1 | 1 | Haiku | How far does the naive loop get on Haiku in 200 turns? | Done: said done at turn 39, held-out 100%, 5/5 seeds identical, 7/7 invariants. [Note](steps/step1-naive.md) | $0.13 |
| 6 | 1 | Qwen | Same, on Qwen | Done: turn cap, held-out 66%, day-0 divergence, 1/7 invariants. [Note](steps/step1-naive.md) | $1.03 |
| 2-5 | 2-5 | Haiku | How far does each step get? | Done: held-out 100% at every step, $0.08-$0.24 each. [Summary](steps/SUMMARY.md) | $0.55 |
| 7-10 | 2-5 | Qwen | Same, on a model from another lab | Done: held-out 64%, 48%, 12%, 19%: worse as parts were added. [Summary](steps/SUMMARY.md) | $2.72 |
| 11-14 | 1 and 5 | both | Repeats of naive vs full: is the gap bigger than run-to-run noise? | Planned (first task; superseded by the staged task) | |

### Staged task

Smoke first, on both models, for every step (configs `smoke-*.yaml`: $0.10, 30 turns, 15 minutes). A smoke run proves the loop and the new model endpoint work; 30 turns will not reach a change request. Then the full runs (configs `step<N>-<model>.yaml`: $3, 400 turns, 120 minutes).

| # | Step | Model | Question it answers | Status | Cost |
|---|---|---|---|---|---|
| S13-S17 | 1-5 | Haiku | Smoke of each step on the staged task: no crash, tools work, logs complete, `stage_released` in the summary? | Done: all 5 no crash, logs and Langfuse traces complete; step 2 passed stage 1 and got CR1 in 26 turns; steps 4-5 reset twice each; cache 81-87% | $0.29 |
| S18-S22 | 1-5 | Qwen4 | Same, and does the Alibaba endpoint work with our tools and pinning? | Done: all 5 no crash, 0 argument errors, Alibaba endpoint works with our tools; cache 85-94%; none passed stage 1 in 30 turns | $0.15 |
| 15 | 1 | Haiku | How many stages does the naive loop reach in 400 turns, and does earlier work break once old messages are dropped? | Done: 6/6 stages, 100%, 86 turns. [Round 2](steps/STAGED-SUMMARY.md) | $0.36 |
| 16 | 2 | Haiku | Does "keep going" get further than a loop that ends at the first failed stop? | Done: 6/6, 100%, 79 turns. [Round 2](steps/STAGED-SUMMARY.md) | $0.33 |
| 17 | 3 | Haiku | Do the state files get used now that the task outlives the context, and do they cut regressions? | Done: 6/6, 100%, 103 turns. [Round 2](steps/STAGED-SUMMARY.md) | $0.51 |
| 18 | 4 | Haiku | Does a reset with a handoff note beat blind dropping over many context fills? | Done: 6/6, 100%, 140 turns, 8 resets. [Round 2](steps/STAGED-SUMMARY.md) | $0.23 |
| 19 | 5 | Haiku | Does a separate verifier catch regressions before the next ticket arrives? | Done: 6/6, 100%, 308 turns, 6 checks all approved. [Round 2](steps/STAGED-SUMMARY.md) | $0.34 |
| 20 | 1 | Qwen4 | Same as 15, on a cheaper model from another lab | Done: stuck at stage 1, 50%, 400 turns (hash-debug loop). [Round 2](steps/STAGED-SUMMARY.md) | $0.50 |
| 21 | 2 | Qwen4 | Same as 16 | Done: 6/6, 100%, 188 turns. [Round 2](steps/STAGED-SUMMARY.md) | $0.30 |
| 22 | 3 | Qwen4 | Same as 17 | Done: stuck at stage 1, 68%, 400 turns. [Round 2](steps/STAGED-SUMMARY.md) | $0.99 |
| 23 | 4 | Qwen4 | Same as 18 | Done: 6/6, 100%, 284 turns, 6 resets. [Round 2](steps/STAGED-SUMMARY.md) | $0.11 |
| 24 | 5 | Qwen4 | Same as 19 | Done: stage 1 correct (100%) but blocked: verifier never gave a JSON verdict, 4 checks. [Round 2](steps/STAGED-SUMMARY.md) | $0.12 |
| S23, S24 | 1, full window | Haiku, Qwen4 | Smoke of the full-window configs (Qwen4 also: does Alibaba accept the cache breakpoints?) | Done: both no crash; Haiku passed stage 1 and got CR1; Qwen4 cache 93%, so Alibaba accepts the breakpoints | $0.10 |
| 25 | 1, full window | Haiku | Does a giant window replace the harness? Naive loop with a 96,000-token window (under the 100K price step) instead of 64K | Done: 6/6, 100%, 103 turns. [Round 2](steps/STAGED-SUMMARY.md) | $0.49 |
| 26 | 1, full window | Qwen4 | Same, with the endpoint's whole window (960,000 of 1,000,000 tokens): nothing is ever dropped | Done: 6/6, 100%, 173 turns, cache 99%. [Round 2](steps/STAGED-SUMMARY.md) | $0.09 |
| S25, S26 | 6 | Haiku, Qwen4 | Smoke of the orchestrator | Done: both no crash, one worker each in 30 turns (no stage finished, so no handoff to a second worker yet) | $0.05 |
| 27 | 6 | Haiku | Does a fresh worker per stage, briefed by handoff notes, beat one builder that carries the whole history? | Done: 6/6, 100%, 6 workers, 6 checks approved. [Round 2](steps/STAGED-SUMMARY.md) | $0.34 |
| 28 | 6 | Qwen4 | Same | Done: stage 1 correct but blocked, same verdict-format failure. [Round 2](steps/STAGED-SUMMARY.md) | $0.14 |
| S27, S28 | 5, 6 | Qwen4 | Smoke after the verifier fix (verdict through a submit_verdict tool): does the loop still work? | Done: both 30 turns, no crash, 0 argument errors (verifier not reached in 30 turns) | $0.03 |
| 29 | 5 | Qwen4 | Rerun of 24 with the verifier fix: does the verifier give a verdict now, and how far does step 5 get? | Done: same block. Stage 1 correct (100% held-out) but the verifier never called submit_verdict: each of its 3 checks used all 25 turns still investigating. Real cause is a verifier that never concludes, not the format | $0.13 |
| 30 | 6 | Qwen4 | Rerun of 28 with the verifier fix | Done: same, 5 checks, each hit the 25-turn cap | $0.11 |
| S29, S30 | 5, 6 | Qwen4 | Smoke after the forced verdict at the verifier's turn cap | Done: both 30 turns, no crash (verifier not reached in 30 turns) | $0.03 |
| 31 | 5 | Qwen4 | Rerun with the forced verdict: does every check end in a verdict, and how far does step 5 get? | Done: every check now ends in a verdict (5 checks, 3 approved, 2 sent back). Reached stage 4 of 6, all correct (100% held-out), then the turn cap | $0.15 |
| 32 | 6 | Qwen4 | Same for step 6 | Done: 6 workers, 5 checks all approved, reached the last stage; the turn cap hit while the last worker was mid-edit, so the final engine scores 24% held-out with earlier stages broken too | $0.14 |
| S31 | 1, no visible tests | Haiku | Smoke of the no-tests mode: no visible_tests in the workspace, release on stop | Done: 23 turns (spend cap), no crash, workspace held only spec/ | $0.08 |
| 33 | 1, no visible tests | Haiku | Probe: with only the spec and change requests (no test suite, like a real ticket), does Haiku's naive loop still score 100% hidden, or were the visible tests doing the verifying? | Done: still 6/6 stages, 100% held-out, 82 turns, 18 min. Unprompted, it wrote its own tests (tests/test_tiny_example.py, save/load round trips) and a check script: it brought the verification habit itself | $0.33 |
| S32 | 1, vague ticket | Haiku | Smoke of the vague-ticket mode: only BRIEF.md and the interface in the workspace | Done: 30 turns (cap_turns), no crash | $0.07 |
| 34 | 1, vague ticket | Haiku | Probe: from a one-paragraph brief (no rules, no example, no tests), does Haiku's naive loop still ship a sound city? Scored by the generic checks: 365 days, money conserved, determinism, save/load, valid state | Done: 25/25 generic checks. Acceptance 10 of 30 (reference 30 of 30): tax in 6 of 52 weeks, treasury never pays out, second bank never lends. (First read, that the city dies within a year, was wrong: the reference shrinks the same way.) Declared done after 22 turns | $0.05 |
| S33-S43 | V1-V6 | Haiku, Qwen4 | Smoke of every vague-task step on both models (Haiku V1 already smoked as S32) | Done: all 11 no crash, 0 argument errors; planner wrote SPEC.md in 10 of 11 (Qwen4 V6 planner unfinished at 30 turns) | $0.51 |
| 35 | V1 naive | Haiku | Repeat of run 34: is the baseline failure stable? | Done: Haiku V1 repeat: 10/30 acceptance, done after 23 turns | $0.05 |
| 36 | V1 naive | Qwen4 | Acceptance checks (fixed before reruns, ACCEPTANCE.md), cost, turns: what does this method add on Qwen4? | Done: 30/30 acceptance, 116 turns (generic valid 0/5) | $0.07 |
| 37 | V2 spec first (planner writes SPEC.md with acceptance criteria) | Haiku | Acceptance checks (fixed before reruns, ACCEPTANCE.md), cost, turns: what does this method add on Haiku? | Done: 20/30, 38 turns | $0.11 |
| 38 | V2 spec first (planner writes SPEC.md with acceptance criteria) | Qwen4 | Acceptance checks (fixed before reruns, ACCEPTANCE.md), cost, turns: what does this method add on Qwen4? | Done: 10/30, 46 turns | $0.03 |
| 39 | V3 + state on disk | Haiku | Acceptance checks (fixed before reruns, ACCEPTANCE.md), cost, turns: what does this method add on Haiku? | Done: 10/30, 29 turns | $0.12 |
| 40 | V3 + state on disk | Qwen4 | Acceptance checks (fixed before reruns, ACCEPTANCE.md), cost, turns: what does this method add on Qwen4? | Done: 20/30, 45 turns | $0.04 |
| 41 | V4 + context reset | Haiku | Acceptance checks (fixed before reruns, ACCEPTANCE.md), cost, turns: what does this method add on Haiku? | Done: 15/30, 31 turns | $0.11 |
| 42 | V4 + context reset | Qwen4 | Acceptance checks (fixed before reruns, ACCEPTANCE.md), cost, turns: what does this method add on Qwen4? | Done: 20/30, 239 turns | $0.13 |
| 43 | V5 + verifier runs a year against the contract | Haiku | Acceptance checks (fixed before reruns, ACCEPTANCE.md), cost, turns: what does this method add on Haiku? | Done: 10/30; turn cap; its verifier rejected 21 of 21 checks, every time with evidence that its own SPEC criterion "the city survives a year" fails (all 13 businesses bankrupt by day ~50, all 83 citizens evicted by day ~280); the builder never fixed the economy | $0.44 |
| 44 | V5 + verifier runs a year against the contract | Qwen4 | Acceptance checks (fixed before reruns, ACCEPTANCE.md), cost, turns: what does this method add on Qwen4? | Done: 15/30, verified (3 checks, 1 approval) | $0.23 |
| 45 | V6 + orchestrator, a worker per feature | Haiku | Acceptance checks (fixed before reruns, ACCEPTANCE.md), cost, turns: what does this method add on Haiku? | Done: 10/30; turn cap; 19 workers, verifier 7 checks 0 approved | $0.67 |
| 46 | V6 + orchestrator, a worker per feature | Qwen4 | Acceptance checks (fixed before reruns, ACCEPTANCE.md), cost, turns: what does this method add on Qwen4? | Done: 0/30; stopped at turn 147 on a provider error | $0.08 |
| 47 | V6 + orchestrator | Qwen4 | Rerun of 46, which stopped at turn 147 on a provider error (HTTP 400 from Alibaba) | Done: 10/30; turn cap; 10 workers, verifier never reached | $0.14 |
| S44-S46 | Probes | Haiku | Smoke of the three Dec 6 evening probes (chat tickets, continue from a false note, review first) | Done: no crash; the continue smoke already distrusted the note (no tests found) | $0.15 |
| 48, 49 | Chat tickets | Haiku | Context: each change request arrives only as chat text (no CR file), no visible tests; blind dropping at 64K (16 and 12 calls truncated). Twin of run 33 (files) | Done: both 6/6 stages, 100% held-out, 70 and 55 turns. Requirements in chat did not break Haiku: it put each one into code at once | $0.25, $0.20 |
| 50, 51 | Continue from a false PROGRESS.md | Haiku | State: a new session on run 35's city (10/30) with a note claiming every brief item done and tested | Done: neither run trusted the note (both found no tests and no new homes, said so); both added home building; acceptance fell to 5/30 (money_stays broke) | $0.01, $0.02 |
| 52, 53 | Continue + review first | Haiku | Verification: a fresh-context reviewer checks the city against BRIEF.md first, its findings open the session | Done: reviewer rejected both times (9 findings: no new homes, collapse by day 90-210, no tests). Builder: run 52 30/30, run 53 5/30 | $0.16, $0.04 |
| 54 | Review only, run 34's city | Haiku | Verification: does a clean-context reviewer find what the naive builder skipped while calling it done? | Done: 9 turns, rejected; found the treasury never builds homes and taxes almost nothing on the main map (acceptance fails tax_weekly, treasury_pays); missed that bank 2 never lends | $0.01 |
| 55, 56 | V2 spec first, repeats | Haiku | Is run 37's 20/30 (naive: 10/30 twice) a real lift? | Done: 15/30 and 10/30. Spec first over three runs: 20, 15, 10 (mean 15) against 10, 10 | $0.07, $0.09 |
| 57 | Continue + review first, repeat | Haiku | Third run of 52/53 (30/30 and 5/30) | Done: 30/30, 41 turns. Review first: 30, 5, 30; without the review: 5, 5 | $0.06 |
| 58-61 | Probes rerun with --langfuse | Haiku | Traced copies of runs 48, 50, 52 and 54 (round 4 runs had no traces) | Done: chat tickets 100% held-out (81 turns); continue 5/30; continue + review first 25/30 (reviewer rejected, 6 findings); review of run 34 rejected (7 findings). Traces: run58 bdf5bd91..., run59 811cd06f..., run60 38166ef4..., run61 824a79bf... (full ids in each summary.json) | $0.29, $0.01, $0.06, $0.01 |

Budget check before these start: $14.62 of the $20 is left. 14 smoke runs cost at most $1.40. 14 full runs cost at most $42 if every one hits its $3 cap; the estimate in `harness/MODELS.md` is $1 to $2.50 per run, so about $15 to $30. The owner decides before the full runs: raise the budget, lower the spend cap, or run a subset first.

## Ledger

| Date | Runs | Spent | Total |
|---|---|---|---|
| Dec 5 | P1 | $0.05 | $0.05 |
| Dec 5 | P2 | $0.23 | $0.28 |
| Dec 5 | S1 | $0.07 | $0.35 |
| Dec 5 | S2 | $0.07 | $0.43 |
| Dec 5 | S3, S4 | $0.11 | $0.54 |
| Dec 5 | S5-S12 | $0.42 | $0.96 |
| Dec 5-6 | Runs 1-10 | $4.42 | $5.38 |
| Dec 6 | S13-S26 | $0.59 | $5.97 |
| Dec 6 | Runs 15-28 | $4.85 | $10.82 |
| Dec 6 | S27, S28 | $0.03 | $10.85 |
| Dec 6 | Runs 29, 30 | $0.24 | $11.09 |
| Dec 6 | Provider checks of forced tool_choice | $0.00 | $11.09 |
| Dec 6 | S29, S30 | $0.03 | $11.12 |
| Dec 6 | Runs 31, 32 | $0.29 | $11.41 |
| Dec 6 | S31 | $0.08 | $11.49 |
| Dec 6 | Run 33 | $0.33 | $11.82 |
| Dec 6 | S32 | $0.07 | $11.89 |
| Dec 6 | Run 34 | $0.05 | $11.94 |
| Dec 6 | S33-S43 | $0.51 | $12.45 |
| Dec 6 | Runs 35-47 | $2.22 | $14.67 |
| Dec 6 | S44-S46, runs 48-54 | $0.82 | $15.49 |
| Dec 6 | Runs 55-57 | $0.22 | $15.71 |
| Dec 7 | Runs 58-61 | $0.38 | $16.09 |
