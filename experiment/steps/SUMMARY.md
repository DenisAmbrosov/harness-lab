# Steps 1-5: summary (runs of Dec 5-6, 2026)

One run per cell, so differences under ~10 points may be noise.

| Step | Haiku held-out | Haiku cost | Qwen held-out | Qwen cost |
|---|---|---|---|---|
| [1 naive](step1-naive.md) | 100% | $0.13 | 66% | $1.03 |
| [2 keep going](step2-keep-going.md) | 100% | $0.08 | 64% | $1.06 |
| [3 state on disk](step3-state-on-disk.md) | 100% | $0.12 | 48% | $0.85 |
| [4 context reset](step4-context-reset.md) | 100% | $0.11 | 12% | $0.40 |
| [5 verifier](step5-verifier.md) | 100% | $0.24 | 19% | $0.41 |

**What this means:**

1. The task is too easy for Haiku 5.5. The naive loop builds a perfect engine in 39 turns and 8 minutes. Haiku did hit the 64K cap (old messages dropped on 8 turns from turn 21), but it had already read what it needed and finished anyway, so the failures the harness parts answer never appear.
2. On Qwen the parts made things worse, not better. Steps 4 and 5 cost it most of its turns in re-reading after resets. Qwen never wrote the state files; Haiku wrote them a few times, mostly near the end of its runs.
3. The headline metric does not discriminate: every Qwen engine diverges on day 0, every Haiku engine never does. Held-out pass rate carries the signal.

The premise "naive fails, each part fixes a failure" does not hold on this task with these models, which is why the task became the staged one (`STAGED-SUMMARY.md`).
