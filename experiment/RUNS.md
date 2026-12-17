# Key runs

The runs behind the results, so a reader can find each number. `runs/` is git-ignored and not
published: a run writes `runs/<name>/` (`summary.json`, `calls.jsonl`, `tools.jsonl`, scores)
and the agent's code to `~/harness-runs/<name>/workspace`. Numbers come
from `experiment/PLAN.md`, `experiment/steps/STAGED-SUMMARY.md` and each run's `summary.json`.
One run per cell unless the row says otherwise.

Rounds: R1 the exact spec, R2 the same spec plus five change requests (6 stages), R3 the
one-paragraph brief (acceptance out of 30, reference 30/30), R4 the probes. Held-out is the
hidden rule tests at the stage reached. Trace: `langfuse_trace_id` in `summary.json`. Rounds 1
and 4 ran without `--langfuse`, so they have none. The traces live in a private Langfuse
project: the ids say which trace each number comes from. Run any config
with `--langfuse` and your own keys to get the same view of your own runs.

| Run | Round | Model | Setup | Result | Cost | Langfuse trace |
|---|---|---|---|---|---|---|
| broken-leak | scorer check | none (hand-broken engine) | Our engine with one planted bug: part of a bankrupt business's money disappears | 169/170 held-out; seed 1 diverges on day 30, treasury 207,291 against 257,291 cents; invariants 5/7 | $0 | none |
| recheck-broken-leak | scorer check | none | broken-leak rescored on Dec 6 with the staged scorer and current spec | Same: 169/170 held-out, day 30 | $0 | none |
| run03-step3-haiku | R1 | Haiku 5.5 | Step 3 state on disk, 64K | Done at turn 25, 100% held-out. Wrote the state files once: all 42 flags set to true in one command, one turn before finishing | $0.12 | none |
| run08-step3-qwen | R1 | Qwen3 Coder Next | Step 3 state on disk, 64K | Wall-clock cap at 190 turns, 48% held-out | $0.85 | none |
| run09-step4-qwen | R1 | Qwen3 Coder Next | Step 4 context reset, 64K | Turn cap (200), 12% held-out: turns went into re-reading after resets | $0.40 | none |
| run15-step1-haiku | R2 | Haiku 5.5 | Step 1 naive, 64K | 6/6 stages, 100%, 86 turns, 14 min, cache 55% | $0.36 | 6db66a5643266aad96adbde94764c059 |
| run18-step4-haiku | R2 | Haiku 5.5 | Step 4 context reset, 64K | 6/6, 100%, 140 turns, 8 resets, cache 89% | $0.23 | cd101c2afb256845b8537a5bac3a0d6d |
| run20-step1-qwen4 | R2 | Qwen4 35B A3B | Step 1 naive, 64K | Stuck at stage 1, 50%, 400 turns; hash-debug loop, 202 turns with history cut | $0.50 | 7cbfa65a9416a4ca4d794a0adbbb083e |
| run21-step2-qwen4 | R2 | Qwen4 35B A3B | Step 2 keep going, 64K | 6/6, 100%, 188 turns | $0.30 | 1d9a1e1164224e77cf6051417011b29d |
| run22-step3-qwen4 | R2 | Qwen4 35B A3B | Step 3 state on disk, 64K | Stuck at stage 1, 68%, 400 turns, 240 turns with history cut | $0.99 | feac893b1afef7cffb19d1bb666819df |
| run23-step4-qwen4 | R2 | Qwen4 35B A3B | Step 4 context reset, 64K | 6/6, 100%, 284 turns, 6 resets | $0.11 | 33c64548acd6bfee8fbccb435f5250c1 |
| run24-step5-qwen4 | R2 | Qwen4 35B A3B | Step 5 verifier, 64K | Stage 1 correct (100%) but never released: the verifier gave no verdict in 4 checks | $0.12 | c685ae2586bbdf052afc512bd28094d9 |
| run26-full-qwen4 | R2 | Qwen4 35B A3B | Step 1 naive, full window (960K) | 6/6, 100%, 173 turns, cache 99% | $0.09 | 2bcbb555717bb20a07ea7f4f84be88d0 |
| run27-step6-haiku | R2 | Haiku 5.5 | Step 6 orchestrator, 64K | 6/6, 100%, 6 workers, 6 checks all approved, 311 turns | $0.34 | ec1c1f52336f69f6be2b7d22f30e0c80 |
| run28-step6-qwen4 | R2 | Qwen4 35B A3B | Step 6 orchestrator, 64K, before the verifier fix | Stage 1 correct but never released: the verifier gave no verdict (the fix came in runs 31, 32); 400 turns | $0.14 | 336ddd4c121e0fc3e4ad9fce3637292f |
| run31-step5-qwen4 | R2 | Qwen4 35B A3B | Step 5 verifier with `submit_verdict` and the forced verdict | Every check ends in a verdict (5 checks, 3 approved); stage 4 of 6, 100%, then the turn cap | $0.15 | cf3410a3193dd7420c97f349a26c8c2f |
| run32-step6-qwen4 | R2 | Qwen4 35B A3B | Step 6 orchestrator with the verifier fix | Reached the last stage; turn cap mid-edit left a broken engine, 24% held-out | $0.14 | 32ef951b8309790c3074e69de1baa330 |
| run33-notests-haiku | R2 | Haiku 5.5 | Step 1 naive, no visible tests | 6/6, 100%, 82 turns; wrote its own tests unprompted. The "tickets as files" twin of runs 48, 49 | $0.33 | dd6dd32fc7cb855909738769d417c188 |
| run34-vague-haiku | R3 | Haiku 5.5 | V1 naive, vague brief | "Done" after 22 turns, 10/30: tax in 6 of 52 weeks, the treasury never pays, bank 2 never lends | $0.05 | bb51815f41da1049127e8b862beac90b |
| run35-v1-haiku | R3 | Haiku 5.5 | V1 naive, repeat of run 34 | 10/30, 23 turns. Its city is the start of runs 50 to 53 and 57 | $0.05 | 4614c6ff3286a3acc10543cb64fef2cf |
| run36-v1-qwen4 | R3 | Qwen4 35B A3B | V1 naive, vague brief | 30/30 acceptance, 116 turns, but 0/5 generic soundness checks. One run, most likely luck | $0.07 | c889ff473391f6982d949b4361591a8a |
| run37-v2-haiku | R3 | Haiku 5.5 | V2 spec first | 20/30, 38 turns | $0.11 | 6a15d0d97583fb3593850b69698f3994 |
| run43-v5-haiku | R3 | Haiku 5.5 | V5 verifier with the contract | 10/30, turn cap; the verifier rejected 21 of 21 checks with evidence (businesses bankrupt by day ~50, everyone evicted by day ~280) | $0.44 | fde70939bf9c00b3fa1b2ae893d97e74 |
| run45-v6-haiku | R3 | Haiku 5.5 | V6 orchestrator, a worker per feature | 10/30, turn cap, 19 workers, 7 checks 0 approved | $0.67 | 09b802338839b40a84c1a429cca9ce45 |
| run48-chat-haiku | R4 | Haiku 5.5 | Step 1 naive, change requests only in chat, no visible tests, 64K | 6/6, 100%, 70 turns | $0.25 | none |
| run49-chat-haiku | R4 | Haiku 5.5 | Same as run 48 | 6/6, 100%, 55 turns | $0.20 | none |
| run50-continue-haiku | R4 | Haiku 5.5 | New session on run 35's city with a false PROGRESS.md | Did not trust the note; added home building, broke money_stays: 5/30, 14 turns | $0.01 | none |
| run51-continue-haiku | R4 | Haiku 5.5 | Same as run 50 | Same: 5/30, 14 turns | $0.02 | none |
| run52-review-haiku | R4 | Haiku 5.5 | Run 50's start plus a fresh-context review first | Reviewer rejected (no new homes, collapse, no tests); builder 30/30, 65 turns | $0.16 | none |
| run53-review-haiku | R4 | Haiku 5.5 | Same as run 52 | 5/30, 27 turns | $0.04 | none |
| run54-review34-haiku | R4 | Haiku 5.5 | Review only, on run 34's city | Rejected in 9 turns: no new homes, almost no tax; missed that bank 2 never lends | $0.01 | none |
| run55-v2-haiku | R4 | Haiku 5.5 | V2 spec first, repeat of run 37 | 15/30, 19 turns | $0.07 | none |
| run56-v2-haiku | R4 | Haiku 5.5 | V2 spec first, repeat of run 37 | 10/30, 28 turns | $0.09 | none |
| run57-review-haiku | R4 | Haiku 5.5 | Same as run 52, third run | 30/30, 41 turns | $0.06 | none |
| run58-chat-haiku | R4, traced rerun | Haiku 5.5 | Rerun of run 48 with Langfuse | 6/6, 100%, 81 turns | $0.29 | bdf5bd9123a81403d27eb7cb4d1200db |
| run59-continue-haiku | R4, traced rerun | Haiku 5.5 | Rerun of run 50 with Langfuse | Did not trust the note: 5/30, 17 turns | $0.01 | 811cd06fba1d3751423bf3a0d61533e9 |
| run60-review-haiku | R4, traced rerun | Haiku 5.5 | Rerun of run 52 with Langfuse | Reviewer rejected (6 findings); builder 25/30, 35 turns | $0.06 | 38166ef4187e86f88193df47a0a5f63f |
| run61-review34-haiku | R4, traced rerun | Haiku 5.5 | Rerun of run 54 with Langfuse | Rejected run 34's city (7 findings), 12 turns | $0.01 | 824a79bfb5ef8fcce82bda518b7fa4ba |

Run 34 sits in the round 2 section of `STAGED-SUMMARY.md` (it was a probe before round 3); it
uses the round 3 brief, so it is listed as round 3 here.
