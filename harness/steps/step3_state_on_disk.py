"""Step 3: state on disk. Step 2 plus one part: two files the agent keeps, read at every restart.

    PROGRESS.md     what is done, what is next (the agent writes it)
    features.json   one entry per spec rule: {"id": "R1", "title": "Load", "passes": false}

The harness writes both files before the first call. The head user message (never dropped)
shows their current contents. It is rendered for the first call and again whenever drop-oldest
drops messages: a drop breaks the cache prefix anyway, so re-rendering then costs nothing extra.

The graph is step 2's; only the model node changes.

V3, the vague task: V2 (planner, SPEC.md) plus these files. features.json has one entry per
`## ` section of SPEC.md ({"id": "F1", "title": ..., "passes": false}), the acceptance criteria
excepted, written after the planner. Source: Anthropic, "Effective harnesses for long-running
agents" (Nov 26, 2025): a JSON feature list with pass flags and a progress file, read at the
start of every session.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from langgraph.graph import END, START, StateGraph

from harness.core.context import Message
from harness.core.run import Run
from harness.core.staging import require_visible_tests
from harness.core.workspace import assert_isolated, commit_if_changed
from harness.steps import planner
from harness.steps import step1_naive as step1
from harness.steps import step2_keep_going as step2
from harness.steps.step1_naive import Node, State

SYSTEM_PROMPT = (
    step1.SYSTEM_PROMPT + " After each piece of work, update PROGRESS.md (what is done, what is"
    ' next). In features.json, set a rule\'s "passes" to true only after its tests pass.'
)
STATE_FILES = ("PROGRESS.md", "features.json")
PROGRESS_START = "# Progress\n\n## Done\n\nNothing yet.\n\n## Next\n\nNot decided yet.\n"
RULE = re.compile(r"^\*\*(R\d+)\.\s+(.+?)\.\*\*", re.MULTILINE)  # **R7. Production.** ...


def features_from_spec(spec: Path) -> list[dict[str, Any]]:
    """One entry per rule in spec/*.md, in the order the spec numbers them."""
    rules = [m.groups() for f in sorted(spec.glob("*.md")) for m in RULE.finditer(f.read_text())]
    rules.sort(key=lambda rule: int(rule[0][1:]))
    return [{"id": rid, "title": title, "passes": False} for rid, title in rules]


def system_prompt(run: Run) -> str:
    if planner.is_vague(run):
        return planner.BUILDER_PROMPT + planner.STATE_FILES_PROMPT
    return SYSTEM_PROMPT


def write_state_files(workspace: Path, vague: bool = False) -> None:
    """Create both files in a fresh workspace and commit them. vague: features from SPEC.md."""
    if vague:
        features = planner.features_from_spec_md(workspace)
    else:
        features = features_from_spec(workspace / "spec")
    (workspace / "features.json").write_text(json.dumps(features, indent=2) + "\n")
    (workspace / "PROGRESS.md").write_text(PROGRESS_START)
    assert_isolated(workspace)  # nothing from hidden_tests/ or reference/ came along
    commit_if_changed(workspace, "harness: PROGRESS.md and features.json")


def head_message(run: Run) -> Message:
    """The first user message: environment facts plus both files, read as read_file shows them."""
    vague = planner.is_vague(run)
    parts = [step1.FIRST_MESSAGE_NO_TESTS if vague else step1.FIRST_MESSAGE]
    for name in STATE_FILES:
        content = run.tools.call("read_file", json.dumps({"path": name})).output
        parts.append(f"Current {name}:\n```\n{content.rstrip()}\n```")
    return {"role": "user", "content": "\n\n".join(parts)}


def model_node(run: Run) -> Node:
    model = step1.model_node(run)

    def model_reading_files(state: State) -> dict[str, Any]:
        messages = state["messages"]
        if run.would_drop(messages):  # old messages go: show the files' current contents
            messages = [messages[0], head_message(run), *messages[2:]]
        return model({**state, "messages": messages})

    return model_reading_files


def build_graph(run: Run) -> Any:
    graph = StateGraph(State)
    graph.add_node("model", model_node(run))
    graph.add_node("tools", step1.tools_node(run))
    graph.add_node("check_tests", step2.check_tests_node(run))
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", step2.after_model, ["tools", "model", "check_tests", END])
    graph.add_edge("tools", "model")
    graph.add_conditional_edges("check_tests", step2.after_check, ["model", END])
    return graph.compile()


def start_messages(run: Run) -> list[Message]:
    return [{"role": "system", "content": system_prompt(run)}, head_message(run)]


def prepare(run: Run, step: int) -> tuple[str, dict[str, Any]]:
    """Steps 3-6 before the first builder call: in the vague task the planner writes SPEC.md
    first; then both state files. Returns (a stop reason if the run ended, summary extras)."""
    require_visible_tests(run.config, step)
    extra: dict[str, Any] = {}
    if planner.is_vague(run):
        plan = planner.run_planner(run)
        extra = planner.plan_summary(plan)
        if plan.stop not in planner.PLANNER_ENDS:  # a run cap or an API error
            return plan.stop, extra
    write_state_files(run.workspace, vague=planner.is_vague(run))
    return "", extra


def run_step(run: Run) -> dict[str, Any]:
    stop, extra = prepare(run, 3)
    if stop:
        return run.write_summary(stop, [], extra)
    start: State = {"messages": start_messages(run), "stop_reason": ""}
    limit = 3 * run.config.caps.max_turns + 10  # a turn is at most three graph steps
    final = build_graph(run).invoke(start, {"recursion_limit": limit})
    return run.write_summary(final["stop_reason"], final["messages"], extra)
