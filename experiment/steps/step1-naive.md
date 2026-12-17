# Step 1: naive loop

**Adds:** model plus four tools in a loop; when the history passes 64K tokens (each model's own count), the oldest messages are dropped. Ends when the model replies without a tool call, or at a cap.

**Failure it answers:** none, it is the baseline.

**Numbers (Dec 5, run 1 Haiku, run 6 Qwen):**

| | Haiku 5.5 | Qwen3 Coder Next |
|---|---|---|
| Stop | said done, turn 39 | turn cap (200) |
| Cost, time | $0.13, 8 min | $1.03, 51 min |
| Visible / held-out tests | 100% / 100% | 87% / 66% |
| Main map, 5 seeds x 120 days | 5/5 identical to the reference | diverges on day 0 in all 5 |
| Invariants | 7/7 | 1/7 |

**What happened:** Haiku read the spec for 15 turns, wrote the engine in about 10 large files (one reply hit the 32,768-token limit), fixed a few tests and stopped with everything passing. Old messages were dropped on 8 turns from turn 21; it did not need them. Qwen worked all 200 turns in small shell calls, got most rules right, and never matched the reference on day 0 (load or opening balances). No leak: the sandbox denies the repo and every read in the log is inside the workspace.
