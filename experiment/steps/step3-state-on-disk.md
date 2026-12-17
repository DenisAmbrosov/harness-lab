# Step 3: state on disk

**Adds:** PROGRESS.md and features.json (one entry per rule) in the workspace; the system prompt asks the agent to update them; their contents are shown again whenever old messages are dropped.

**Failure it answers:** forgetting what was done once old messages drop.

**Numbers (run 3 Haiku, run 8 Qwen):**

| | Haiku 5.5 | Qwen3 Coder Next |
|---|---|---|
| Stop | tests pass, turn 25 | wall clock cap (120 min), turn 190 |
| Cost, time | $0.12, 12 min | $0.85, 121 min |
| Visible / held-out | 100% / 100% | 73% / 48% |
| Main map | 5/5 identical | day 0 in all 5 |
| Invariants | 7/7 | 1/7 |

**What happened:** Haiku wrote PROGRESS.md and features.json twice (turns 10 and 24 of 25), mostly as a closing note; Qwen never wrote them, in the smoke or the full run. The instruction alone did little. Qwen stopped 20 times and keep-going sent it back each time; it ran out of wall time.
