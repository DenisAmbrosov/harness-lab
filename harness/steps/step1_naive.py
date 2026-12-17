"""Step 1: the naive harness. One loop: the model calls tools until it stops calling them.

    START -> model -> (tool calls?) -> tools -> model -> ... -> END

A reply cut off at the output limit is not a stop: its partial tool calls are dropped, a
factual note says so, and the model is called again.

No plan, no progress file, no verifier, no compaction. When the history is too long,
the oldest messages are dropped (see harness/core/context.py). Caps end the run.

In a staged task (harness/core/staging.py) a stop also runs the visible tests: if they pass
and a next change request exists, it arrives and the loop goes on. Otherwise the run ends.

With task.visible_tests false the workspace has no visible tests: the prompts only name spec/,
and a stop releases the next change request without running tests. A stop after the last one
ends the run as "done_unverified".

With task.mode vague the workspace has BRIEF.md and the interface in spec_vague/ only: one
build, no change requests, and the first stop ends the run as "done_unverified".
"""

from __future__ import annotations

from typing import Any, Protocol, TypedDict

from langgraph.graph import END, START, StateGraph

from harness.core.context import Message
from harness.core.run import Run, after_cut_off, is_cut_off
from harness.core.staging import after_pass, release_next, run_visible_tests

SYSTEM_PROMPT = "Build the engine described in spec/ so the tests in visible_tests/ pass."
FIRST_MESSAGE = (
    "Your current directory is the workspace. Environment: use `python` and `pytest`"
    " (python3 and git are not available), no network access. Start."
)
# task.visible_tests false: nothing about tests (verifying is what later steps add).
SYSTEM_PROMPT_NO_TESTS = "Build the engine described in spec/."
SYSTEM_PROMPT_NO_TESTS_STAGED = (
    "Build the engine described in spec/, and the change requests as they arrive."
)
# task.mode vague: a brief instead of the spec; the first message is FIRST_MESSAGE_NO_TESTS.
SYSTEM_PROMPT_VAGUE = "Build what BRIEF.md describes, following the interface in spec_vague/."
FIRST_MESSAGE_NO_TESTS = (
    "Your current directory is the workspace. Environment: use `python`"
    " (python3 and git are not available), no network access. Start."
)


class State(TypedDict):
    messages: list[Message]
    stop_reason: str  # empty while running


class Node(Protocol):
    """A graph node: reads the state, returns the keys it changes."""

    def __call__(self, state: State) -> dict[str, Any]: ...


def model_node(run: Run) -> Node:
    def model(state: State) -> dict[str, Any]:
        reply, kept, stop = run.call_model(state["messages"])
        if reply is None:  # a cap was hit (or the API failed): stop cleanly
            return {"messages": kept, "stop_reason": stop}
        if is_cut_off(
            reply, run.config.model.max_tokens
        ):  # output limit hit: not done, and nothing to execute
            return {"messages": [*kept, *after_cut_off(reply, run.config.model.max_tokens)]}
        messages = [*kept, reply.message]
        if not reply.message.get("tool_calls"):  # the model says it is done
            return {"messages": messages, "stop_reason": "no_tool_calls"}
        return {"messages": messages}

    return model


def tools_node(run: Run) -> Node:
    def tools(state: State) -> dict[str, Any]:
        results = run.run_tools(state["messages"][-1])
        return {"messages": [*state["messages"], *results]}

    return tools


def next_stage_node(run: Run) -> Node:
    """Staged task only: on a stop, release the next change request if the tests pass.
    Without visible tests: release it at once; a stop after the last one is "done_unverified"."""

    def next_stage(state: State) -> dict[str, Any]:
        if not run.config.task.visible_tests:
            arrival = release_next(run)
            if arrival is None:
                return {"stop_reason": "done_unverified"}
            return {"messages": [*state["messages"], arrival], "stop_reason": ""}
        if not run_visible_tests(run).passed:
            return {}
        arrival = after_pass(run)
        if arrival is None:  # the last stage passed: the run ends as a plain stop
            return {}
        return {"messages": [*state["messages"], arrival], "stop_reason": ""}

    return next_stage


def after_model(state: State) -> str:
    if state["stop_reason"]:
        return END
    return "tools" if state["messages"][-1].get("tool_calls") else "model"


def after_model_staged(state: State) -> str:
    if state["stop_reason"] == "no_tool_calls":
        return "next_stage"
    return after_model(state)


def after_next_stage(state: State) -> str:
    return END if state["stop_reason"] else "model"


def build_graph(run: Run, staged: bool = False) -> Any:
    """staged: the run's task has change requests (never for step 5's verifier)."""
    graph = StateGraph(State)
    graph.add_node("model", model_node(run))
    graph.add_node("tools", tools_node(run))
    graph.add_edge(START, "model")
    if staged:
        graph.add_node("next_stage", next_stage_node(run))
        graph.add_conditional_edges(
            "model", after_model_staged, ["tools", "model", "next_stage", END]
        )
        graph.add_conditional_edges("next_stage", after_next_stage, ["model", END])
    else:
        graph.add_conditional_edges("model", after_model, ["tools", "model", END])
    graph.add_edge("tools", "model")
    return graph.compile()


def start_messages(run: Run) -> list[Message]:
    if run.config.task.mode == "vague":
        system, first = SYSTEM_PROMPT_VAGUE, FIRST_MESSAGE_NO_TESTS
    elif run.config.task.visible_tests:
        system, first = SYSTEM_PROMPT, FIRST_MESSAGE
    else:
        staged = run.change_requests > 0
        system = SYSTEM_PROMPT_NO_TESTS_STAGED if staged else SYSTEM_PROMPT_NO_TESTS
        first = FIRST_MESSAGE_NO_TESTS
    first = run.config.task.first_message or first
    return [{"role": "system", "content": system}, {"role": "user", "content": first}]


def run_step(run: Run) -> dict[str, Any]:
    messages = start_messages(run)
    extra: dict[str, Any] = {}
    if run.config.task.review_first:  # a fresh reviewer first; its findings open the session
        from harness.steps import review  # review imports this module

        stop, approve, findings = review.run_review(run)
        extra["review"] = {"stop": stop, "approve": approve, "findings": findings}
        if stop not in review.REVIEW_ENDS:  # a run cap or an API error
            return run.write_summary(stop, [], extra)
        note = review.findings_text(approve, findings)
        messages[-1] = {**messages[-1], "content": f"{messages[-1]['content']}\n\n{note}"}
    start: State = {"messages": messages, "stop_reason": ""}
    limit = 2 * run.config.caps.max_turns + 10  # each turn is two graph steps (or a stage check)
    # Without visible tests every stop goes through next_stage, so it can end "done_unverified".
    staged = run.change_requests > 0 or not run.config.task.visible_tests
    final = build_graph(run, staged).invoke(start, {"recursion_limit": limit})
    return run.write_summary(final["stop_reason"], final["messages"], extra or None)
