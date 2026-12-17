# Step 5: separate verifier

**Adds:** before "done", a fresh-context verifier (same model, same sandbox, read the spec, run tests, write its own checks) returns approve or reject with findings. Rejections go back to the builder. Shares the run's budget.

**Failure it answers:** the agent grading its own work.

**Numbers (run 5 Haiku, run 10 Qwen):**

| | Haiku 5.5 | Qwen3 Coder Next |
|---|---|---|
| Stop | verified, turn 182 | turn cap (200) |
| Resets | 10 | 4 |
| Verifications | 1, approved | 0 (never stopped) |
| Cost, time | $0.24, 21 min | $0.41, 18 min |
| Visible / held-out | 100% / 100% | 37% / 19% |
| Main map | 5/5 identical | day 0 in all 5 |
| Invariants | 7/7 | 3/7 |

**What happened:** Haiku's verifier checked invariants I1-I7 after every day on the main map for 7 seeds and approved; the scorer agrees. Qwen never reached the verifier. As in step 4, resets cost Qwen most of its turns. Haiku wrote the state files six times (turns 88-173); Qwen never.
