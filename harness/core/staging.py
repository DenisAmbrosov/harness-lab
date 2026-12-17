"""The staged task in a run: the visible-tests check and the release of the next change request.

Part of the task environment, the same for every step: when the agent stops and the visible
tests of the current stage pass, the next change request (harness/core/stages.py) is copied
into the workspace and the agent gets one message about it. A repo without change requests
is a one-stage task and nothing here releases anything.

With task.visible_tests false there are no visible tests to run: a stop releases the next
change request as it is (a product owner trusting "done"), and only step 1 supports that. The
vague task (task.mode vague) has no tests and no change requests; steps 2-6 support it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from harness.core import stages
from harness.core.config import RunConfig
from harness.core.context import Message
from harness.core.run import Run
from harness.core.tools import relative_paths
from harness.core.workspace import assert_isolated, commit_if_changed

# --tb=no keeps the output short, so the summary at its end survives the shell's output limit.
TEST_COMMAND = "python -m pytest visible_tests -q --tb=no"
TAIL_LINES = 15
COUNTS = re.compile(r"(\d+) (passed|failed|errors?|skipped|xfailed|xpassed)")


@dataclass(frozen=True)
class VisibleTests:
    passed: bool  # pytest exited 0
    counts: str  # "31 passed, 12 failed", or "" when pytest printed no summary
    tail: str  # the last TAIL_LINES lines of the output


def run_visible_tests(run: Run) -> VisibleTests:
    """Run the visible tests in the agent's own sandbox and venv, as run_shell would."""
    turn = run.budget.turns
    trace = run.tracer.start_tool(turn, "_visible_tests", TEST_COMMAND)
    res = run.tools.run_shell(TEST_COMMAND)
    output = relative_paths(res.output, run.tools.replacements)
    run.tracer.end_tool(trace, output, res.ok)
    lines = [line for line in output.strip().splitlines() if line.strip()]
    summary = next((line for line in reversed(lines) if COUNTS.search(line)), "")
    counts = ", ".join(f"{n} {word}" for n, word in COUNTS.findall(summary))
    tail = "\n".join(lines[-TAIL_LINES:])
    run.log.tool({"turn": turn, "tool": "_visible_tests", "ok": res.ok, "output": tail})
    return VisibleTests(res.ok, counts, tail)


def record_pass(run: Run) -> None:
    """The current stage's visible tests passed at a stop."""
    run.totals.stage_passed = max(run.totals.stage_passed, run.stage)


def release_next(run: Run) -> Message | None:
    """Release the next change request into the workspace and commit it. Returns the arrival
    message, or None when there is no next one (the task is done)."""
    cr = run.stage
    if run.repo_root is None or cr > run.change_requests:
        return None
    with_tests = run.config.task.visible_tests
    in_file = run.config.task.tickets_in == "files"
    rel = stages.release(
        run.repo_root, run.workspace, cr, visible_tests=with_tests, ticket_file=in_file
    )
    assert_isolated(run.workspace, released=cr, visible_tests=with_tests)
    commit_if_changed(run.workspace, f"environment: change request {cr}")
    turn = run.budget.turns
    run.totals.releases.append({"cr": cr, "turn": turn})
    run.log.tool({"turn": turn, "tool": "_release", "cr": cr, "retired": rel.retired})
    return {"role": "user", "content": stages.arrival_message(rel)}


def after_pass(run: Run) -> Message | None:
    """Record the pass, then release the next change request if there is one."""
    record_pass(run)
    return release_next(run)


def require_visible_tests(config: RunConfig, step: int) -> None:
    """Steps 2-6 check the visible tests at a stop; they refuse a spec task without them. The
    vague task has none by design: there the steps treat a stop as the agent's own "done"."""
    if not config.task.visible_tests and config.task.mode != "vague":
        raise ValueError(
            f"step {step} needs visible tests; not built for task.visible_tests false yet"
        )
