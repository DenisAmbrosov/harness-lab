"""The vague task's spec-first part (V2 on): a planner writes SPEC.md before any code.

Sources:
- Anthropic, "agents for hours" workshop (May 18, 2026, 17:05-40:10): planner, generator,
  evaluator. The planner turns a short request into a full spec with product decisions; before
  code, generator and evaluator agree a "sprint contract" of testable assertions via files on
  disk, and the evaluator grades against the contract, not the one-shot spec.
- Factory, Alvoeiro, "the multi-agent architecture that actually ships" (May 6, 2026, 4:27-6:35):
  the orchestrator writes a validation contract during planning, before any code, so
  correctness is defined independently of the implementation ("tests written after
  implementation confirm decisions").

At our scale: one planner call loop, the same model with the same tools and sandbox, in its own
context. It reads BRIEF.md and spec_vague/INTERFACE.md and writes SPEC.md: exact rules with
numbers, one `##` section per feature in build order, and a `## Acceptance criteria` section
(the contract). Only SPEC.md is kept: any other file the planner wrote is restored (git), and
SPEC.md is committed. A stop without SPEC.md gets one reminder. The planner has its own turn
cap (planner.max_turns) inside the run's caps; at the cap the builder starts with whatever
exists.

Also here: the vague task's builder prompts, the feature list from SPEC.md's sections (V3) and
the acceptance criteria the verifier gets (V5).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from harness.core.context import Message
from harness.core.run import Run
from harness.core.workspace import commit_if_changed, git
from harness.steps import step1_naive as step1

SPEC = "SPEC.md"
PLANNER_TURN_CAP = "cap_planner_turns"
# How the planner may end without ending the run (anything else is a run cap or an API error).
PLANNER_ENDS = ("no_tool_calls", PLANNER_TURN_CAP)

PLANNER_PROMPT = (
    "You are a planner. BRIEF.md is a request for a city simulation and spec_vague/INTERFACE.md"
    " the interface other code needs. Another agent will build it from your spec alone, so"
    " write SPEC.md before any code exists: exact rules with numbers for everything the brief"
    " asks for (what happens each day and in what order, every amount, rate, threshold and"
    " starting value), one `## ` section per feature, in the order to build them. End with a"
    " section `## Acceptance criteria`: checks that would show the city works over a full year"
    " on the main map, each one measurable through the interface. Write no code. When SPEC.md"
    " is written, stop."
)
PLANNER_REMINDER: Message = {"role": "user", "content": "SPEC.md does not exist yet. Write it."}
BUILDER_PROMPT = (
    "Build what SPEC.md specifies, following the interface in spec_vague/."
    " BRIEF.md is the original request."
)
STATE_FILES_PROMPT = (
    " After each piece of work, update PROGRESS.md (what is done, what is next). In"
    ' features.json, set a feature\'s "passes" to true only after you have checked that it works.'
)
NO_CRITERIA = (
    "SPEC.md has no acceptance criteria. Check that the city does what BRIEF.md describes"
    " over a full year."
)

HEADING = re.compile(r"^##\s+(.+?)\s*#*\s*$", re.MULTILINE)
ACCEPTANCE = re.compile(r"acceptance", re.IGNORECASE)


@dataclass(frozen=True)
class Plan:
    stop: str  # the planner loop's stop reason
    written: bool  # SPEC.md exists after planning
    turns: int  # model calls the planner made


def is_vague(run: Run) -> bool:
    return run.config.task.mode == "vague"


def spec_text(workspace: Path) -> str:
    path = workspace / SPEC
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""


def sections(text: str) -> list[tuple[str, str]]:
    """(title, body) of every `## ` section, in order."""
    found = list(HEADING.finditer(text))
    out = []
    for i, match in enumerate(found):
        end = found[i + 1].start() if i + 1 < len(found) else len(text)
        out.append((match.group(1).strip(), text[match.end() : end].strip()))
    return out


def features_from_spec_md(workspace: Path) -> list[dict[str, Any]]:
    """One feature per `## ` section of SPEC.md, the acceptance criteria excepted."""
    titles = [t for t, _ in sections(spec_text(workspace)) if not ACCEPTANCE.search(t)]
    return [{"id": f"F{i}", "title": t, "passes": False} for i, t in enumerate(titles, start=1)]


def acceptance_criteria(workspace: Path) -> str:
    """SPEC.md's acceptance criteria section (the contract), or a fallback sentence."""
    for title, body in sections(spec_text(workspace)):
        if ACCEPTANCE.search(title) and body:
            return body
    return NO_CRITERIA


def builder_start(run: Run) -> list[Message]:
    """V2's builder: SPEC.md instead of the brief, no state files."""
    return [
        {"role": "system", "content": BUILDER_PROMPT},
        {"role": "user", "content": step1.FIRST_MESSAGE_NO_TESTS},
    ]


def _keep_only_spec(run: Run, base: str) -> list[str]:
    """Undo every change since `base` except SPEC.md, then commit SPEC.md. Returns the paths
    restored."""
    ws = run.workspace
    spec = spec_text(ws) if (ws / SPEC).is_file() else None
    tracked = git(ws, "diff", "--name-only", base).splitlines()
    untracked = git(ws, "ls-files", "--others", "--exclude-standard").splitlines()
    restored = sorted({*tracked, *untracked} - {SPEC})
    git(ws, "reset", "-q", "--hard", base)
    git(ws, "clean", "-fdq")
    if spec is not None:
        (ws / SPEC).write_text(spec, encoding="utf-8")
    sha = commit_if_changed(ws, "planner: SPEC.md")
    if sha:
        run.totals.commits.append(sha)
    return restored


def run_planner(run: Run) -> Plan:
    """Write SPEC.md in the planner's own context. Run caps end it like any loop."""
    commits_before = len(run.totals.commits)
    base = git(run.workspace, "rev-parse", "HEAD")
    planner = replace(run, log=run.log.tagged("planner"), tracer=run.tracer.child("planner"))
    messages: list[Message] = [
        {"role": "system", "content": PLANNER_PROMPT},
        {"role": "user", "content": step1.FIRST_MESSAGE_NO_TESTS},
    ]
    cap = run.config.planner.max_turns
    turns_before = run.budget.turns
    stop = ""
    with run.budget.turn_cap(cap, PLANNER_TURN_CAP):
        graph = step1.build_graph(planner)
        for attempt in range(2):
            start: step1.State = {"messages": messages, "stop_reason": ""}
            final = graph.invoke(start, {"recursion_limit": 2 * cap + 10})
            stop, messages = final["stop_reason"], final["messages"]
            if attempt or stop != "no_tool_calls" or (run.workspace / SPEC).is_file():
                break
            messages = [*messages, PLANNER_REMINDER]
    del run.totals.commits[commits_before:]  # the per-turn commits are squashed below
    restored = _keep_only_spec(run, base)
    written = (run.workspace / SPEC).is_file()
    turns = run.budget.turns - turns_before
    planner.log.tool(
        {
            "turn": run.budget.turns,
            "tool": "_planner",
            "stop": stop,
            "spec_written": written,
            "restored": restored,
            "features": len(features_from_spec_md(run.workspace)),
        }
    )
    planner.tracer.close({"spec_written": written, "stop": stop})
    return Plan(stop, written, turns)


def plan_summary(plan: Plan) -> dict[str, Any]:
    return {"planner_turns": plan.turns, "spec_written": plan.written}
