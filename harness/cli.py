"""uv run python -m harness run --config harness/configs/<task>/<file> --name <run_name> [--dry-run]
[--langfuse]

Configs by task: spec/, vague/, probes/ (each with smoke/), retired/; dry-run.yaml at the top."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

from harness.core import sandbox
from harness.core.caps import Budget
from harness.core.config import Prices, RunConfig, load_config
from harness.core.model import (
    ModelClient,
    OpenRouterClient,
    ScriptedModel,
    dry_run_script,
    read_api_key,
)
from harness.core.pricing import fetch_prices
from harness.core.run import Run
from harness.core.runlog import RunLog
from harness.core.staging import require_visible_tests
from harness.core.tools import Tools
from harness.core.tracing import LangfuseTracer, NoTracer
from harness.core.workspace import continue_workspace, create_workspace, make_shell_venv
from harness.steps import (
    review,
    step1_naive,
    step2_keep_going,
    step3_state_on_disk,
    step4_context_reset,
    step5_verifier,
    step6_orchestrator,
)

REPO_ROOT = Path(__file__).resolve().parents[1]

STEPS: dict[str, Callable[[Run], dict[str, Any]]] = {
    "step1_naive": step1_naive.run_step,
    "step2_keep_going": step2_keep_going.run_step,
    "step3_state_on_disk": step3_state_on_disk.run_step,
    "step4_context_reset": step4_context_reset.run_step,
    "step5_verifier": step5_verifier.run_step,
    "step6_orchestrator": step6_orchestrator.run_step,
    "review": review.run_step,
}


def prepare_run(
    config: RunConfig,
    name: str,
    model: ModelClient,
    prices: Prices,
    runs_dir: Path,
    repo_root: Path = REPO_ROOT,
    make_venv: bool = True,
    budget: Budget | None = None,
    workspace_root: Path | None = None,
    tracer: NoTracer | LangfuseTracer | None = None,
) -> Run:
    """Logs go to runs_dir/<name>/ (in the repo); workspace and venv to workspace_root/<name>/."""
    run_dir = runs_dir / name
    root = (workspace_root or Path(config.workspace_root).expanduser()).resolve() / name
    if root.is_relative_to(repo_root.resolve()):
        raise ValueError(f"workspace must be outside the repo: {root}")
    if run_dir.exists() or root.exists():
        raise FileExistsError(f"run already exists: {run_dir} or {root}")
    run_dir.mkdir(parents=True)
    workspace = root / "workspace"
    task = config.task
    create_workspace(repo_root, workspace, visible_tests=task.visible_tests, mode=task.mode)
    if task.start_from:
        source = Path(task.start_from).expanduser().resolve()
        if source.is_relative_to(repo_root.resolve()):
            raise ValueError(f"start_from must be outside the repo: {source}")
        continue_workspace(workspace, source, repo_root / task.seed_dir if task.seed_dir else None)
    venv_bin = make_shell_venv(root / "venv") if make_venv and config.shell.python_venv else None
    profile = None
    if config.shell.sandbox:
        if not sandbox.available():
            raise RuntimeError("shell.sandbox is on but sandbox-exec is not available")
        python = sandbox.python_home(root / "venv")
        read_only = [root / "venv", *([python] if python else [])]
        profile = run_dir / "sandbox.sb"
        profile.write_text(sandbox.build_profile(workspace, read_only, deny=[repo_root]))
    else:
        print(
            "WARNING: shell.sandbox is off. The model's shell commands run with your user's"
            " rights: they can read your files and reach the network. Use a throwaway user,"
            " VM or container.",
            file=sys.stderr,
        )
    (run_dir / "config.json").write_text(json.dumps(_config_dict(config), indent=2) + "\n")
    return Run(
        name=name,
        config=config,
        model=model,
        tools=Tools(workspace, config.shell, venv_bin, profile),
        budget=budget or Budget(config.caps),
        prices=prices,
        log=RunLog(run_dir),
        tracer=tracer or NoTracer(),
        repo_root=repo_root,
    )


def _config_dict(config: RunConfig) -> dict[str, Any]:
    return asdict(config)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m harness")
    sub = parser.add_subparsers(dest="command", required=True)
    run_p = sub.add_parser("run", help="run an agent under test")
    run_p.add_argument("--config", type=Path, required=True)
    run_p.add_argument("--name", required=True)
    run_p.add_argument("--dry-run", action="store_true", help="fake scripted model, no network")
    run_p.add_argument("--runs-dir", type=Path, default=REPO_ROOT / "runs")
    run_p.add_argument("--workspace-root", type=Path, help="overrides the config's workspace_root")
    run_p.add_argument(
        "--langfuse", action="store_true", help="trace every call to Langfuse (keys in .env)"
    )
    args = parser.parse_args(argv)

    config = load_config(args.config)
    if config.step not in ("step1_naive", "review"):  # fail before a workspace is made
        require_visible_tests(config, int(config.step.removeprefix("step").split("_")[0]))
    model: ModelClient
    if args.dry_run:
        model, prices = ScriptedModel(dry_run_script), Prices(0.0, 0.0, 0.0)
    else:
        prices = config.prices or fetch_prices(config.model)
        model = OpenRouterClient(config.model, read_api_key(REPO_ROOT / ".env"))
    tracer = (
        LangfuseTracer(args.name, config.model.id, REPO_ROOT / ".env")
        if args.langfuse
        else NoTracer()
    )
    run = prepare_run(
        config,
        args.name,
        model,
        prices,
        args.runs_dir,
        make_venv=not args.dry_run,
        workspace_root=args.workspace_root,
        tracer=tracer,
    )
    try:
        summary = STEPS[config.step](run)
    except BaseException:
        tracer.finish({"stop_reason": "crash"})
        raise
    tracer.finish(summary)
    print(json.dumps(summary, indent=2))
    return 0
