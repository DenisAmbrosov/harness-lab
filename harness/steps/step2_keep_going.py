"""Step 2: keep going. Step 1 plus one part: a stop is checked against the visible tests.

    START -> model -> (tool calls?) -> tools -> model -> ...
                   -> (no tool calls) -> check_tests -> (all pass) -> END
                                                     -> (some fail) -> model

When the model replies without tool calls, the harness runs the visible tests itself. If they
all pass, the run is done (or, in a staged task, the next change request arrives and the model
is called again). If not, the model is told the counts and the end of the summary, and called
again. Caps still end the run.

V2, the vague task (task.mode vague): there are no tests, so a stop is the agent's own "done"
("done_unverified"). This step's part there is spec first: before the builder starts, a planner
in its own context writes SPEC.md, exact rules plus acceptance criteria, and the builder builds
SPEC.md. Sources: the Anthropic workshop's planner and sprint contract, Factory's validation
contract written before code (harness/steps/planner.py).
"""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph

from harness.core.context import Message
from harness.core.run import Run
from harness.core.staging import (
    VisibleTests,
    after_pass,
    record_pass,
    require_visible_tests,
    run_visible_tests,
)
from harness.steps import planner
from harness.steps import step1_naive as step1
from harness.steps.step1_naive import Node, State


def tests_fail_message(tests: VisibleTests) -> Message:
    counts = f": {tests.counts}" if tests.counts else ""
    text = f"You stopped, but the visible tests fail{counts}. Continue.\n\n{tests.tail}"
    return {"role": "user", "content": text}


def check_tests_node(run: Run, release: bool = True) -> Node:
    """release=False (step 5): a pass only records the stage; the release waits for approval."""

    def check_tests(state: State) -> dict[str, Any]:
        if run.config.task.mode == "vague":  # no tests: the stop is the agent's own "done"
            return {"stop_reason": "done_unverified"}
        tests = run_visible_tests(run)
        if tests.passed:
            if not release:
                record_pass(run)
                return {"stop_reason": "done_tests_pass"}
            arrival = after_pass(run)
            if arrival:  # the next change request: keep going
                return {"messages": [*state["messages"], arrival], "stop_reason": ""}
            return {"stop_reason": "done_tests_pass"}
        return {"messages": [*state["messages"], tests_fail_message(tests)], "stop_reason": ""}

    return check_tests


def after_model(state: State) -> str:
    if state["stop_reason"] == "no_tool_calls":  # the model says it is done: check that
        return "check_tests"
    return step1.after_model(state)


def after_check(state: State) -> str:
    return END if state["stop_reason"] else "model"


def build_graph(run: Run) -> Any:
    graph = StateGraph(State)
    graph.add_node("model", step1.model_node(run))
    graph.add_node("tools", step1.tools_node(run))
    graph.add_node("check_tests", check_tests_node(run))
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", after_model, ["tools", "model", "check_tests", END])
    graph.add_edge("tools", "model")
    graph.add_conditional_edges("check_tests", after_check, ["model", END])
    return graph.compile()


def run_step(run: Run) -> dict[str, Any]:
    require_visible_tests(run.config, 2)
    messages: list[Message] = [
        {"role": "system", "content": step1.SYSTEM_PROMPT},
        {"role": "user", "content": step1.FIRST_MESSAGE},
    ]
    extra: dict[str, Any] = {}
    if planner.is_vague(run):
        plan = planner.run_planner(run)
        extra = planner.plan_summary(plan)
        if plan.stop not in planner.PLANNER_ENDS:  # a run cap or an API error
            return run.write_summary(plan.stop, [], extra)
        messages = planner.builder_start(run)
    start: State = {"messages": messages, "stop_reason": ""}
    limit = 3 * run.config.caps.max_turns + 10  # a turn is at most three graph steps
    final = build_graph(run).invoke(start, {"recursion_limit": limit})
    return run.write_summary(final["stop_reason"], final["messages"], extra)
