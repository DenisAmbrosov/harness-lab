# Candidate models

Fetched 2026-12-05 from `https://openrouter.ai/api/v1/models/<id>/endpoints` (public, no key).
Prices are USD per million tokens for the pinned provider (the first entry of `provider_order`,
fallbacks off), which is what the harness falls back to when OpenRouter returns no cost.
The model-level list price is often lower: it shows the cheapest endpoint, usually an fp4 host.

| Config (under `harness/configs/`) | Model id | Pinned provider | Input | Output | Cache read | Context |
|---|---|---|---|---|---|---|
| `spec/step1-haiku-5.5.yaml` | `anthropic/claude-haiku-5.5` | anthropic | 0.10 | 0.50 | 0.01 | 1M |
| `retired/step1-qwen3-coder-next.yaml` | `qwen/qwen3-coder-next` | parasail (bf16, only host) | 0.12 | 0.80 | 0.07 | 262K |
| `retired/step1-glm-5.3-flash.yaml` | `z-ai/glm-5.3-flash` | z-ai (fp8) | 0.15 | 0.50 | 0.03 | 1M |
| `retired/step1-deepseek-v4.1-flash.yaml` | `deepseek/deepseek-v4.1-flash-1017` | deepseek | 0.15 | 0.60 | 0.003 | 1M |
| (no config) | `qwen/qwen4-35b-a3b` | alibaba | 0.06 | 0.36 | 0.003 | 1M |

Haiku 5.5 prices rise 5x above 100K prompt tokens; the 64K context cap keeps every call below that.

## Output limit per reply (max_tokens)

`max_completion_tokens` of the pinned endpoint, fetched 2026-12-05 from the same public URL:

| Model id | Pinned provider | Max output | Context |
|---|---|---|---|
| `anthropic/claude-haiku-5.5` | anthropic | 128,000 | 1,000,000 |
| `qwen/qwen3-coder-next` | parasail (bf16) | 235,929 | 262,144 |

Both step1 and smoke configs of these two models use `max_tokens: 32768`, the same for both
and well inside both limits. 8,192 cut off 13 of Haiku's 30 smoke replies (S1).

Worst case for one call (64K prompt, no cache hits, all 32,768 output tokens): Haiku
$0.023, Qwen $0.034. With the $0.10 smoke cap, a call still starts while under $0.077 (Haiku)
or $0.066 (Qwen) has been spent; S1 and S2 each spent $0.07 in 30 turns.

## Pilot run estimate

Assumed: 200 turns (the turn cap), average prompt 40K tokens (history grows to the 64K cap and
stays there), 1.5K output tokens per turn. That is 200 x 40K = 8M input and 200 x 1.5K = 0.3M output.

| Model | No cache hits | 80% of input from cache |
|---|---|---|
| Haiku 5.5 | 8 x 0.10 + 0.3 x 0.50 = $0.95 | 1.6 x 0.10 + 6.4 x 0.01 + 0.15 = $0.37 |
| Qwen3 Coder Next | 8 x 0.12 + 0.3 x 0.80 = $1.20 | 1.6 x 0.12 + 6.4 x 0.07 + 0.24 = $0.88 |
| GLM 5.3 Flash | 8 x 0.15 + 0.3 x 0.50 = $1.35 | 1.6 x 0.15 + 6.4 x 0.03 + 0.15 = $0.58 |
| DeepSeek V4.1 Flash | 8 x 0.15 + 0.3 x 0.60 = $1.38 | 1.6 x 0.15 + 6.4 x 0.003 + 0.18 = $0.44 |

Step 1 sends no `cache_control`, so Anthropic will not cache: use the left column for Haiku.
Drop-oldest truncation also changes the prompt prefix once the cap is hit, which breaks caching
for every provider from that turn on. All runs stay under the $3.00 spend cap.

## Staged task (Dec 6, 2026): Haiku 5.5 and Qwen4 35B A3B

Qwen3 Coder Next is retired. Its configs (`harness/configs/retired/*-qwen3-coder-next.yaml`)
stay as the record of runs P2, S2-S12 and 6-10 and are marked RETIRED. GLM and DeepSeek were
never run; their configs are in `retired/` too. The second model is now
`qwen/qwen4-35b-a3b`, pinned to `alibaba`, fallbacks off.

Fetched 2026-12-06 from `https://openrouter.ai/api/v1/models/<id>/endpoints`:

| Model id | Pinned provider | Input | Output | Cache read | Cache write | Context | Max output |
|---|---|---|---|---|---|---|---|
| `anthropic/claude-haiku-5.5` | anthropic | 0.10 | 0.50 | 0.01 | 0.125 | 1,000,000 | 128,000 |
| `qwen/qwen4-35b-a3b` | alibaba | 0.06 | 0.36 | 0.003 | 0.075 | 1,000,000 | 131,072 |

- `max_tokens` is 32,768 for both models in every config, inside both output limits.
- Haiku's prices rise 5x above 100,000 prompt tokens (input 0.50, output 2.50).
- Alibaba does not cache on its own (`supports_implicit_caching` is false): it caches at
  explicit `cache_control` breakpoints, like Anthropic. The harness sends breakpoints only to
  Anthropic models unless a config sets `model.cache_control: true`. The 64K Qwen4 configs do
  not set it, so their requests have the same shape as the Qwen3 runs and nothing is cached.
  The full-window Qwen4 configs set it. **Not verified:** no paid call was made, so whether
  Alibaba accepts the breakpoints through OpenRouter is first seen in smoke run S24. If that
  run stops with `model_error`, remove the line; the run then costs about 20x more input.

### Configs

In `harness/configs/spec/`, smoke configs in `harness/configs/spec/smoke/`.

| Purpose | Haiku 5.5 | Qwen4 35B A3B |
|---|---|---|
| Steps 1-6, full ($3, 400 turns, 120 min) | `step<N>-haiku-5.5.yaml` | `step<N>-qwen4-35b-a3b.yaml` |
| Steps 1-6, smoke ($0.10, 30 turns, 15 min) | `smoke-haiku-5.5.yaml` (step 1), `smoke-step<N>-haiku-5.5.yaml` | `smoke-qwen4-35b-a3b.yaml`, `smoke-step<N>-qwen4-35b-a3b.yaml` |
| Full window, naive loop | `step1-fullwindow-haiku-5.5.yaml` (96,000 tokens) | `step1-fullwindow-qwen4-35b-a3b.yaml` (960,000 tokens) |
| Full window, smoke | `smoke-step1-fullwindow-haiku-5.5.yaml` | `smoke-step1-fullwindow-qwen4-35b-a3b.yaml` |

The turn cap should bind before the clock: 400 turns in 120 minutes is 18 s per turn. Haiku
took 12 s per turn in run 1 and Qwen3 15 s in run 6. Qwen4 on Alibaba has not been timed.

### Cost estimate per full run (400 turns, 1.5K output tokens per turn)

| Run | Input tokens | No cache hits | With cache hits |
|---|---|---|---|
| Haiku, 64K cap (avg prompt 50K) | 20M | 2.00 + 0.30 = $2.30 | 80% cached: 0.40 + 0.16 + 0.30 = $0.86 |
| Qwen4, 64K cap (avg prompt 50K) | 20M | 1.20 + 0.22 = $1.42 | not cached (see above) |
| Haiku, 96K window (avg prompt 80K) | 32M | 3.20 + 0.30: the $3 cap ends it near turn 340 | cached until the window fills, then every turn drops old messages and misses the cache |
| Qwen4, 960K window (prompt grows to about 1M, avg 500K) | 200M | $12: the $3 cap ends it near turn 200 | 0.60 read + 0.08 write + 0.22 = about $0.90 |

In step 1 the naive loop drops old messages on every turn once the cap is reached, which
breaks the cache, so Haiku's naive run sits near the left column and may reach the $3 cap
close to turn 400. Steps 4-6 reset at 48K and keep more of the cache.

### The spend check and the full window

Before every call the harness assumes the worst: the whole context cap as prompt, no cache
hits, all 32,768 output tokens. A call starts only if that still fits under the spend cap.

| Config | Worst case per call | A call still starts while spent is under |
|---|---|---|
| Haiku, 64K | 0.0064 + 0.0164 = $0.023 | $2.977 ($0.077 in a smoke run) |
| Qwen4, 64K | 0.0038 + 0.0118 = $0.016 | $2.984 ($0.084) |
| Haiku, 96K window | 0.0096 + 0.0164 = $0.026 | $2.974 ($0.074) |
| Qwen4, 960K window | 0.0576 + 0.0118 = $0.069 | $2.931 ($0.031) |

The check uses the real size of the history, not the cap, so early calls reserve far less. In
the Qwen4 full-window smoke run the history stays small in 30 turns, so the $0.10 cap does not
stop it early. Haiku's window is set to 96,000, not 100,000: the cap is an estimate scaled by
the last call's real token count, and 4% of room keeps every real prompt under the price step.
`tests/test_harness_configs.py` checks these numbers against the configs.
