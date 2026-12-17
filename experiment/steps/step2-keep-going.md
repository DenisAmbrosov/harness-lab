# Step 2: keep going

**Adds:** when the model stops, the harness runs the visible tests itself. All pass: done. Otherwise: "You stopped, but the visible tests fail: N failed, M passed. Continue." plus the last 15 lines of pytest output.

**Failure it answers:** stopping early with failing tests.

**Numbers (run 2 Haiku, run 7 Qwen):**

| | Haiku 5.5 | Qwen3 Coder Next |
|---|---|---|
| Stop | tests pass, turn 23 | turn cap (200) |
| Cost, time | $0.08, 7 min | $1.06, 39 min |
| Visible / held-out | 100% / 100% | 88% / 64% |
| Main map | 5/5 identical | day 0 in all 5 |
| Invariants | 7/7 | 3/7 |

**What happened:** the part never fired on Haiku (it stopped once, with all tests passing) and never fired on Qwen (it never stopped). Same as step 1 within what one run can tell.
