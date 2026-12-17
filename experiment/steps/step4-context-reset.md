# Step 4: context reset with a handoff

**Adds:** at 75% of the 64K context the model writes a handoff note (no tool calls), then the history resets to the system prompt, the state files and that note. Blind dropping stays only as a safety net.

**Failure it answers:** context rot from blind dropping.

**Numbers (run 4 Haiku, run 9 Qwen):**

| | Haiku 5.5 | Qwen3 Coder Next |
|---|---|---|
| Stop | tests pass, turn 68 | turn cap (200) |
| Resets | 3 | 4 (turns 27, 68, 114, 168) |
| Cost, time | $0.11, 11 min | $0.40, 16 min |
| Visible / held-out | 100% / 100% | 28% / 12% |
| Main map | 5/5 identical | day 0 in all 5 |
| Invariants | 7/7 | 0/7 (city does not load) |

**What happened:** the handoff notes were sensible (what was fixed, which test fails, next step). But after each reset Qwen re-read the spec and its own 1,600-line `city/city.py` in small slices: 70 file reads against 16 in step 1. Re-orienting ate the fixed 200 turns, and the engine ended worse. Haiku took 3 times more turns than in step 2 for the same result, and wrote the state files once, at turn 67 of 68. Qwen never wrote them.
