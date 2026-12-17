"""Step 4: context management. Step 3 plus one part: a reset with a handoff instead of blind
dropping.

    START -> manage_context -> model -> (tool calls?) -> tools -> manage_context
                                     -> (no tool calls) -> check_tests -> (all pass) -> END
                                                        check_tests -> (fail) -> manage_context

Before every model call, manage_context measures the history in the model's own tokens. Above
context.reset_at_fraction of context.max_tokens (75%), the model writes a handoff note in one
extra call, then the history is reset to: system prompt, head message (both state files read
again), the handoff note. Drop-oldest stays only as a safety net for a single turn that still
overflows.

V4, the vague task: V3 plus the same reset; the handoff note asks what does not work yet
instead of which tests fail. Source: Anthropic, "Effective harnesses" (Nov 26, 2025): fresh
windows plus a structured handoff instead of compaction alone.
"""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph

from harness.core.context import Message
from harness.core.run import Run
from harness.steps import step1_naive as step1
from harness.steps import step2_keep_going as step2
from harness.steps import step3_state_on_disk as step3


class State(step1.State):
    resets: int  # context resets so far


HANDOFF_REQUEST: Message = {
    "role": "user",
    "content": (
        "Your context is almost full and will be reset. Write a handoff note for your next"
        " context: what was done, the current state, which tests fail, the next steps."
        " Under 800 words. No tool calls."
    ),
}


HANDOFF_REQUEST_VAGUE: Message = {
    "role": "user",
    "content": (
        "Your context is almost full and will be reset. Write a handoff note for your next"
        " context: what was done, the current state, what does not work yet, the next steps."
        " Under 800 words. No tool calls."
    ),
}


def handoff_request(run: Run) -> Message:
    return HANDOFF_REQUEST_VAGUE if run.config.task.mode == "vague" else HANDOFF_REQUEST


def handoff_message(note: str) -> Message:
    return {"role": "user", "content": f"Handoff from your previous context:\n\n{note}"}


def manage_context_node(run: Run) -> Any:
    ctx = run.config.context
    threshold = int(ctx.max_tokens * ctx.reset_at_fraction)

    def manage_context(state: State) -> dict[str, Any]:
        before = run.context_tokens(state["messages"])
        if before <= threshold:
            return {}
        reply, _, stop = run.call_model(
            [*state["messages"], handoff_request(run)], tool_choice="none"
        )
        if reply is None:  # a cap was hit (or the API failed): stop cleanly
            return {"stop_reason": stop}
        note = str(reply.message.get("content") or "").strip() or "(no note)"
        messages = [*step3.start_messages(run), handoff_message(note)]
        after = run.context_tokens(messages)
        turn = run.budget.turns
        run.log.tool(
            {"turn": turn, "tool": "_context_reset", "tokens_before": before, "tokens_after": after}
        )
        return {"messages": messages, "resets": state["resets"] + 1}

    return manage_context


def after_manage(state: State) -> str:
    return END if state["stop_reason"] else "model"


def build_graph(run: Run) -> Any:
    graph = StateGraph(State)
    graph.add_node("manage_context", manage_context_node(run))
    graph.add_node("model", step3.model_node(run))
    graph.add_node("tools", step1.tools_node(run))
    graph.add_node("check_tests", step2.check_tests_node(run))
    graph.add_edge(START, "manage_context")
    graph.add_conditional_edges("manage_context", after_manage, ["model", END])
    graph.add_conditional_edges(
        "model",
        step2.after_model,
        {"tools": "tools", "model": "manage_context", "check_tests": "check_tests", END: END},
    )
    graph.add_edge("tools", "manage_context")
    graph.add_conditional_edges(
        "check_tests", step2.after_check, {"model": "manage_context", END: END}
    )
    return graph.compile()


def run_step(run: Run) -> dict[str, Any]:
    stop, extra = step3.prepare(run, 4)
    if stop:
        return run.write_summary(stop, [], extra)
    start: State = {"messages": step3.start_messages(run), "stop_reason": "", "resets": 0}
    limit = 4 * run.config.caps.max_turns + 10  # a turn is at most four graph steps
    final = build_graph(run).invoke(start, {"recursion_limit": limit})
    return run.write_summary(
        final["stop_reason"], final["messages"], {**extra, "context_resets": final["resets"]}
    )
