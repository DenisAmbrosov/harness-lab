# Round 2: the staged task (runs of Dec 6, 2026)

Stage 1 plus five change requests that rewrite earlier rules (spec/changes/CR1-CR5.md). Caps: 400 turns, $3, 120 min. One run per cell. Scores are hidden tests at every stage reached.

| Step | Haiku 5.5 | Qwen4-35B-A3B |
|---|---|---|
| 1 naive, 64K | 6/6 stages, 100%, 86 turns, $0.36 | stuck at stage 1, 50%, 400 turns, $0.50 |
| 2 keep going | 6/6, 100%, 79 turns, $0.33 | 6/6, 100%, 188 turns, $0.30 |
| 3 state on disk | 6/6, 100%, 103 turns, $0.51 | stuck at stage 1, 68%, 400 turns, $0.99 |
| 4 context reset | 6/6, 100%, 140 turns, 8 resets, $0.23 | 6/6, 100%, 284 turns, 6 resets, $0.11 |
| 5 verifier | 6/6, 100%, 6 checks all approved, $0.34 | stage 1 correct (100%) but never released: 4 checks, no verdict, $0.12 |
| 6 orchestrator | 6/6, 100%, 6 workers, $0.34 | same as step 5: 3 checks, no verdict, $0.14 |
| naive, full window | 6/6, 100%, 103 turns, $0.49 (96K) | 6/6, 100%, 173 turns, $0.09 (960K, cache 99%) |

**What it says:**

1. Haiku 5.5 does the whole staged task with the naive loop. Five times the work did not break it. On this task, long-run reliability for Haiku is in the weights.
2. Qwen4 at 64K got stuck twice (steps 1 and 3), both times in a long hash-debugging loop while blind dropping removed old messages (202 and 240 truncated turns). The two steps where it finished (2 and 4) differ from 1 and 3 by luck as much as by the part: run 20 hit the output limit at the same turn where run 21 stopped cleanly. One run per cell cannot separate the parts from noise on Qwen4.
3. Qwen4 with its full window and the naive loop finished everything for 9 cents. Nothing was ever dropped, and 99% of input came from cache. On a task that fits the window, a big cheap window plus caching replaced the harness.
4. Our verifier is a harness bug on Qwen4: it never ended with the JSON verdict the harness parses, so every check counted as a rejection and a correct engine was blocked for 300 turns. Haiku's verifier gave the verdict every time.

**Verifier fix (runs 31-32, Qwen4):** the real cause was a verifier that never concludes: every check used all 25 of its turns. Fix: the verdict is a `submit_verdict` tool, and at the cap the harness forces one call to it. After the fix every check ends in a verdict. Step 5 reached stage 4 of 6 (all correct); step 6 reached the last stage, but the turn cap hit mid-edit and left a broken engine (24% held-out).

**No visible tests (run 33, Haiku, naive loop):** only the spec and the change requests, no test suite. Still 6/6 stages, 100% held-out, 82 turns, $0.33. Without being told, Haiku wrote its own tests (the worked example, save/load round trips) and a check script. The verification habit is in its weights.

**Vague ticket (run 34, Haiku, naive loop):** only a one-paragraph BRIEF.md and the interface. Done in 22 turns, 7 min, $0.05; passes all 25 generic soundness checks. Its economy shrinks over a year, but so does our reference engine's (the original rules shrink the economy too), so that is not the failure. The failure is parts of the brief skipped or broken: the treasury collected tax in only 6 of 52 weeks and never paid for anything, and the second bank never lent. Acceptance checks ([ACCEPTANCE.md](ACCEPTANCE.md), fixed before any rerun): run 34 passes 10 of 30, the reference 30 of 30.

## Round 3: the vague brief, one method per step (runs 35-47, Dec 6)

Acceptance checks (hidden, fixed before these runs, [ACCEPTANCE.md](ACCEPTANCE.md)); one run per cell; each run's 5 seeds behave alike, so a score is effectively 6 yes/no checks.

| Step | Haiku 5.5 | Qwen4 |
|---|---|---|
| V1 naive | 10/30 (and 10/30 in run 34) | 30/30 |
| V2 spec first | 20/30 | 10/30 |
| V3 + state on disk | 10/30 | 20/30 |
| V4 + context reset | 15/30 | 20/30 |
| V5 + verifier with the contract | 10/30, 21 checks, 0 approved | 15/30, 3 checks, 1 approved |
| V6 + orchestrator | 10/30 | 0/30 (provider error), rerun 10/30 |

**What it says:** no method lifts the acceptance score consistently on either model; Qwen4's 30/30 with the naive loop is most likely luck. The clear result is about honesty of "done": Haiku's own SPEC demanded that the city survive a year; its verifier ran the year 21 times and rejected every time with evidence (all businesses bankrupt by day ~50, everyone evicted by day ~280), where the naive loop declared a similar city done after 22 turns. The verifier turned a false "done" into an honest "not done", but the builder could not redesign the economy in 400 turns. Our acceptance checks do not include survival because our own reference collapses too, so they cannot show this difference. Total spend $14.67 of $19.

## Round 4: probes for single methods (runs 48-57, Dec 6 evening)

Haiku only, $1 cap per run. Conditions the research says break agents, each with its method.

| Probe | Without the method | With the method |
|---|---|---|
| Context: change requests only in chat, blind dropping at 64K | runs 48, 49, 58: 100% all three | run 33 (tickets as files): 100% ($0.33) |
| State: new session from a false PROGRESS.md ("all done and tested") on run 35's city (10/30) | runs 50, 51, 59: 5/30 each; all distrusted the note, added homes, broke money_stays | |
| Verification: same start, a fresh-context reviewer's findings open the session | runs 50, 51, 59: 5/30 each | runs 52, 53, 57, 60: 30/30, 5/30, 30/30, 25/30 |
| Verification: reviewer alone on run 34's "done" city | naive builder: "done" | run 54: rejected in 9 turns for 1 cent; found no new homes and almost no tax (2 of the 4 failed acceptance checks); missed that bank 2 never lends |
| Spec first, repeats | V1: 10/30, 10/30 | V2: 20, 15, 10 (runs 37, 55, 56) |

**What it says:** the triggers the research names did not break Haiku: it turned chat requirements into code at once, and it checked a false note instead of trusting it. The habits are in the weights. The clearest Claude before/after is a clean-context review: same model, same city, its findings took the session from 5/30 to 25/30 or more in three of four runs. Spec first lifts a little (mean 15 against 10). Four runs per cell at most. Runs 58-61 (Dec 7) are traced reruns for the video. Total $16.09 of $19.

