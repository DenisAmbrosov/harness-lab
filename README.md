# harness-lab

An experiment on long-running coding agents: how much long-run reliability can you build in
the harness (the code around the model), and how much is already in the model?

Agents under test build a city-simulation engine (a 24 by 24 grid, 83 citizens, homes, jobs,
rent, banks, a treasury, a ledger where money is never created or lost). They get a spec and,
in most setups, a few visible tests. We keep a reference engine and a hidden test suite that
compares any engine to the reference day by day. The harness is written in LangGraph, one
module per method (keep going, state on disk, context reset, verifier, orchestrator, review),
and every model call can be traced in Langfuse. Models: Claude Haiku 5.5, Qwen4 35B A3B and,
in round 1 only, Qwen3 Coder Next, all through OpenRouter at temperature 0.

## Results

Four rounds, Dec 5-6, 2026, plus four traced reruns on Dec 7. Runs are numbered 1 to 61; 11 to
14 were planned and dropped, so 57 full runs plus smoke runs, $16.09 spent of a $19 budget.
**Most cells were run once, a few up to three times.** This is an experiment, not a benchmark:
read every number as one observation. Full tables: `experiment/steps/STAGED-SUMMARY.md` (rounds
2 to 4), `experiment/steps/SUMMARY.md` (round 1), run list and ledger: `experiment/PLAN.md`.

| Round | Task | Runs | Headline (one run per cell unless noted) |
|---|---|---|---|
| 1 | Exact spec, 42 rules | 1-10 | Haiku: 100% held-out at every step, naive loop included, $0.08 to $0.24 a run. Qwen3 Coder Next: 66%, 64%, 48%, 12%, 19% for steps 1 to 5, worse as parts were added. |
| 2 | Same spec plus five change requests that rewrite earlier rules | 15-33 | Haiku: 6/6 stages, 100% held-out in every setup, naive loop included ($0.36; $0.23 with a context reset). Qwen4 at 64K: stuck at stage 1 in steps 1 and 3, finished in steps 2 and 4 (partly luck). Qwen4 with its full window and the naive loop: 6/6, 100%, $0.09. |
| 3 | A one-paragraph brief, scored by 30 hidden acceptance checks | 34-47 | Haiku naive: "done" after 22 turns, 10/30 (twice; reference 30/30). No method lifted acceptance consistently on either model. Haiku's verifier rejected a collapsing city 21 times out of 21, with evidence. |
| 4 | Probes for single methods, Haiku only, up to four runs per cell (58-61 are traced reruns) | 48-61 | Change requests only in chat: 100% three times. A false PROGRESS.md: not trusted, but 5/30 three times. A fresh-context review before the session: 30, 5, 30, 25 against 5, 5, 5 without. Spec first: mean 15/30 (20, 15, 10) against 10/30 (10, 10). |

The key runs, with their Langfuse trace ids: `experiment/RUNS.md`. The traces themselves
are in a private Langfuse project; run with `--langfuse` to trace your own.

Not in the repo: the run logs (`runs/`, git-ignored), the agents' workspaces, so the probe
configs that continue an earlier city (`start_from`) need you to make that city first, and the
hand-broken engine used to check the scorer.

## Repo layout

| Path | What it is |
|---|---|
| `spec/` | The exact task: `CITY.md` (42 rules), formats, the main map, a tiny worked example. `spec/changes/` holds the five change requests (CR1 to CR5) and their worked examples. |
| `spec_vague/` | The vague task: `BRIEF.md` (one paragraph), `INTERFACE.md`, the main map. |
| `visible_tests/` | The tests an agent gets at stage 1. |
| `stages/cr<k>/` | What arrives with change request k: its visible tests and `retired.txt` (tests of rules it replaces). |
| `reference/city/` | Our reference engine, Python stdlib only. `CITY_STAGE=4` (or `stage=4`) runs it at any stage. |
| `hidden_tests/` | The hidden suite: held-out rule scenarios, 5 seeds of the main map for 120 days against stored reference hashes, invariants every day, determinism and resume. Never shown to agents. |
| `crosscheck/engine_b/` | A second engine written from the rules only, by a different model than the reference, diffed against the reference by `tools/crosscheck.py`. |
| `harness/` | The harness. `cli.py` is the entry point, `core/` the shared pieces (model client, tools, sandbox, context, workspace, staging, tracing), `steps/` one module per method, `configs/` one YAML per run setup. `MODELS.md`: prices and limits. |
| `tools/` | Scorers, the stage checker, the run comparison table, the pre-commit hook. |
| `tests/` | Tests of our own code (reference, harness, scorers). |
| `experiment/` | Plan, run ledger, results, how the staged task was built. |
| `runs/` | Run logs and scores, git-ignored. Workspaces live outside the repo (`workspace_root` in the config, `~/harness-runs` by default). |

Configs (`harness/configs/`):

| Folder | Holds |
|---|---|
| `spec/` | Rounds 1 and 2: `step<N>-<model>.yaml` for steps 1 to 6, plus the full-window and no-visible-tests variants. Smoke versions in `spec/smoke/`. |
| `vague/` | Round 3: `step<N>-vague-<model>.yaml`. Smoke versions in `vague/smoke/`. |
| `probes/` | Round 4: chat tickets, continue from a false note, continue with a review first, review only. Smoke versions in `probes/smoke/`. |
| `retired/` | Qwen3 Coder Next (round 1) and two candidate models (GLM, DeepSeek) not used in the experiment. |
| `dry-run.yaml` | A fake scripted model, for tests and dry runs. |

## Setup and check

Needs [uv](https://docs.astral.sh/uv/) and Python 3.12. The shell sandbox uses macOS
`sandbox-exec`, so real runs (and dry runs of configs with `shell.sandbox: true`) need macOS.

    uv sync && make check

`make check` runs ruff, the format check, mypy and pytest (our tests, the visible tests and the
hidden suite against the reference). CI runs the same. To run it before every commit:

    ln -sf ../../tools/pre-commit .git/hooks/pre-commit

Check the staged task against the reference (also part of `make check`):

    uv run python tools/stage_check.py prove      # each ticket's tests fail before, pass after
    uv run python tools/stage_check.py hidden     # no held-out scenario passes a stage early
    uv run python tools/stage_check.py retire     # rewrite the retired.txt files

## Security: this runs code written by a model

A real run lets a model write code and shell commands, and the harness executes them on your
machine. Read this before the first real run.

- The shell runs inside macOS `sandbox-exec` (`harness/core/sandbox.py`): no network, writes
  only in the workspace, no reads of this repo (your `.env`, `hidden_tests/`) or your home
  folder, and no access to the workspace's `.git`, which the harness itself commits with hooks
  and `fsmonitor` turned off. The shell gets a minimal environment with no API keys.
- The sandbox is macOS only. On Linux a config with `shell.sandbox: true` refuses to start.
  Turning it off runs the model's commands with your rights: use a throwaway user, a VM or a
  container for that.
- The scorers (`tools/score*.py`) import and run the agent's code outside the sandbox, with
  credential-like environment variables removed. Score untrusted runs in a VM or container too.
- Dry runs (`--dry-run`) and `make check` call no model and run no model-written code.

## Running a step

Always do a dry run first. It uses a scripted fake model, makes no network call and costs
nothing, but builds the real workspace and writes real logs:

    uv run python -m harness run --config harness/configs/spec/step1-haiku-5.5.yaml --name try1 --dry-run

Then the real run (this spends money, up to the config's `caps.max_spend_usd`):

    uv run python -m harness run --config harness/configs/spec/step1-haiku-5.5.yaml --name run99-step1-haiku --langfuse

Keys go in `.env` at the repo root (git-ignored). The code reads these names:

- `OPENROUTER_API_KEY`: every real run (`harness/core/model.py`)
- `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` and `LANGFUSE_BASE_URL` (or `LANGFUSE_HOST`):
  only with `--langfuse` (`harness/core/tracing.py`)

A run writes `runs/<name>/`: `config.json`, `calls.jsonl` (every model call), `tools.jsonl`
(every tool call), `summary.json` (stop reason, turns, tokens, cache hit rate, cost, stages,
`langfuse_trace_id`), and `sandbox.sb`. The agent's workspace is a git repo at
`<workspace_root>/<name>/workspace`. Caps on turns, spend and wall time end a run.

What an agent gets: `spec/` (without `reviews/` and `changes/`) and `visible_tests/`, or only
`spec_vague/` for the vague task. Never `hidden_tests/`, `reference/`, `stages/`, `crosscheck/`,
`tools/`, `tests/` or `runs/` (`harness/core/workspace.py`, `assert_isolated`). In the staged
task the next change request arrives when the agent stops and the visible tests pass
(`harness/core/staging.py`, `release_next`), the same way in every step.

## Scoring

Exact and staged task, against the hidden suite:

    uv run python tools/score.py PATH/TO/ENGINE [--name NAME] [--stage N]

`PATH/TO/ENGINE` is the folder holding the agent's `city/` package, for example
`~/harness-runs/run15-step1-haiku/workspace`. The stage is `--stage`, else `stage_released` in
`runs/<name>/summary.json`. It writes `runs/<name>/score.json`: visible and held-out pass rates
per tier and per stage (a low rate on an earlier stage is a regression), the first divergent
day per seed, invariants, determinism and resume.

Vague task, against the hidden acceptance checks (`experiment/steps/ACCEPTANCE.md`):

    uv run python tools/score_acceptance.py PATH/TO/ENGINE --name NAME

and against generic soundness checks (a year runs, money is conserved, determinism, save and
load): `uv run python tools/score_generic.py PATH/TO/ENGINE --name NAME`.

One table of many runs, beyond pass and fail (turns, cost, cache, resets, verifier checks,
regressions):

    uv run python tools/compare_runs.py --from 15 --to 33 --out experiment/steps/COMPARISON.md

After any change to the reference, the spec or a ticket, regenerate the hidden fixtures with
`uv run python hidden_tests/generate_fixtures.py` and the worked examples with
`uv run python tools/tiny_expected.py`.

## Methods to code

Open the files in this order. Run numbers: `experiment/RUNS.md`.

| Topic | Files and functions, in reading order |
|---|---|
| Setup: model, harness, task, judge | `harness/cli.py` (`main`, `prepare_run`, the `STEPS` table); `harness/core/workspace.py` (`create_workspace`, `assert_isolated`: what the agent gets); `harness/core/run.py` (`Run`: caps, logs, the model call); `harness/core/tracing.py` (`LangfuseTracer`); `spec/CITY.md`; `reference/city/engine.py` (`City`); `hidden_tests/test_hidden_compare.py` (day-by-day fingerprint); `tools/score.py` (`score`); `crosscheck/engine_b/README.md` and `tools/crosscheck.py` (the second engine) |
| Context engineering | `harness/steps/step1_naive.py` (`build_graph`, `model_node`, `tools_node`: the whole loop); `harness/core/context.py` (`drop_oldest`: the blind cut); `harness/steps/step4_context_reset.py` (`manage_context_node`, `handoff_request`, `reset_at_fraction` in the config); `harness/configs/spec/step1-fullwindow-qwen4-35b-a3b.yaml` (the full window); `harness/configs/probes/step1-chattickets-haiku-5.5.yaml` (tickets only in chat) |
| State on disk | `harness/steps/step3_state_on_disk.py` (`features_from_spec`, `write_state_files`, `head_message`: the files are re-read at every restart); `experiment/seeds/false-progress/PROGRESS.md` (the false note); `harness/core/workspace.py` (`continue_workspace`: a new session on an old city); `harness/configs/probes/step1-continue-haiku-5.5.yaml` |
| Verification and review | `harness/steps/step2_keep_going.py` (`check_tests_node`: the harness runs the tests when the model stops); `harness/steps/planner.py` (`PLANNER_PROMPT`, `run_planner`, `acceptance_criteria`: spec first); `harness/steps/step5_verifier.py` (`VERIFIER_PROMPT`, `VERIFIER_PROMPT_VAGUE`, `read_verdict`, `forced_verdict`, `restore_workspace`, `run_verifier`); `harness/steps/review.py` (`REVIEW_PROMPT`, `run_review`, `findings_text`) and `review_first` in `harness/steps/step1_naive.py` (`run_step`); `tools/score_acceptance.py` (our hidden judge) |
| Architectures | `harness/steps/step6_orchestrator.py` (`build_graph`, `hand_over_node`, `brief_message`, `feature_brief`: the orchestrator is code, one fresh worker per ticket or feature, the verifier between them) |

## License

MIT, see `LICENSE`.

## Rules

`hidden_tests/` must never be copied, mounted or quoted into an agent's workspace or prompt.
`reference/` stays standard library only and deterministic. Review criteria: `REVIEW.md`.
