"""Step 6: an orchestrator. Step 5 plus one part: every stage gets a fresh worker.

    START -> manage_context -> model -> (tool calls?) -> tools -> manage_context
                            model -> (no tool calls) -> check_tests
    check_tests -> (fail) -> manage_context
    check_tests -> (all pass) -> verify
         verify -> (reject) -> manage_context
         verify -> (approve, last stage) -> END
         verify -> (approve) -> hand_over -> manage_context (a new worker)

In a staged task (harness/core/staging.py) step 5 keeps one builder through all change requests.
Here the orchestrator ends the worker when its stage is verified: the worker writes a handoff
note in one last call, the next change request is released, and a new worker starts with an
empty context: the system prompt, the head message (both state files read again) and a brief
from the orchestrator. The brief holds every handoff note so far, oldest first, and the arrival
message of the change request. It stays in the worker's context through step 4's resets.

The orchestrator is code, not a model: it adds one model call per stage (the note). Workers are
the same model with the same tools. All calls share the run's caps. In a task without change
requests this is step 5.

V6, the vague task: the planner writes SPEC.md and splits it into features (its `## `
sections, in build order; features.json). One fresh worker per feature: its brief holds the
handoff notes of the workers before it and its one feature. A worker's stop ends its feature: it
writes a handoff note (what was done, what was left undone, commands run and their exit codes,
issues found) and the next worker starts. After the last feature the verifier checks the whole
city against the contract (V5); a rejection goes back to the last worker. Sources: Factory,
Alvoeiro (May 6, 2026): an orchestrator plans features and a validation contract, workers run
one at a time from clean context and hand over in a fixed format, validation at the end of a
milestone; Anthropic workshop: planner, generator, evaluator.
"""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph

from harness.core.context import Message
from harness.core.run import Run
from harness.core.runlog import clip
from harness.core.staging import release_next
from harness.steps import planner
from harness.steps import step1_naive as step1
from harness.steps import step2_keep_going as step2
from harness.steps import step3_state_on_disk as step3
from harness.steps import step4_context_reset as step4
from harness.steps import step5_verifier as step5


class State(step5.State):
    notes: list[str]  # the handoff note of every finished worker, oldest first
    brief: Message | None  # the orchestrator's message to the current worker (None: the first)
    workers: int  # workers started so far


STAGE_VERIFIED = "stage_verified"  # an inner reason: routes to hand_over, never ends the run
NOTE_REQUEST: Message = {
    "role": "user",
    "content": (
        "This stage is finished and verified. A new worker with an empty context takes over"
        " for the next change request. Write a handoff note for it: what exists (the files and"
        " what each does), the decisions made so far, what is fragile. Under 600 words."
        " No tool calls."
    ),
}


FEATURE_NOTE_REQUEST: Message = {
    "role": "user",
    "content": (
        "Your feature is finished. A new worker with an empty context takes over for the next"
        " feature. Write a handoff note for it: what was done, what was left undone, the"
        " commands you ran and their exit codes, issues found. Under 600 words. No tool calls."
    ),
}
WHOLE_SPEC = "everything in SPEC.md"


def feature_brief(notes: list[str], features: list[str], number: int) -> Message:
    """What the orchestrator tells the worker for feature `number` (1-based)."""
    parts = []
    if notes:
        parts.append("You take over this workspace from the workers before you. Their notes:")
        parts += [f"After feature {i}:\n{note}" for i, note in enumerate(notes, start=1)]
    title = features[number - 1]
    parts.append(
        f"You are worker {number} of {len(features)}. Your feature: F{number}, {title}"
        " (its section in SPEC.md). Build only this feature on top of what exists, check that"
        " it works, then stop."
    )
    return {"role": "user", "content": "\n\n".join(parts)}


def brief_message(notes: list[str], arrival: str) -> Message:
    """What the orchestrator tells a new worker: the notes of the workers before it, then the
    change request that just arrived."""
    parts = ["You take over this workspace from the workers before you. Their handoff notes:"]
    parts += [f"After stage {stage}:\n{note}" for stage, note in enumerate(notes, start=1)]
    parts.append(arrival)
    return {"role": "user", "content": "\n\n".join(parts)}


def manage_context_node(run: Run) -> Any:
    """Step 4's reset, with the orchestrator's brief kept right after the head message."""
    inner = step4.manage_context_node(run)

    def manage_context(state: State) -> dict[str, Any]:
        out: dict[str, Any] = inner(state)
        brief = state["brief"]
        if brief is not None and "messages" in out:  # a reset happened
            head, rest = out["messages"][:2], out["messages"][2:]
            out = {**out, "messages": [*head, brief, *rest]}
        return out

    return manage_context


def verify_node(run: Run) -> Any:
    """Step 5's verification. An approval ends the run at the last stage; before that it ends
    the worker (hand_over)."""

    def verify(state: State) -> dict[str, Any]:
        number = state["verifications"] + 1
        stop, approve, findings = step5.run_verifier(run, number)
        counts = {"verifications": number, "approvals": state["approvals"] + approve}
        if stop not in step5.VERIFICATION_ENDS:  # a run cap or an API error
            return {**counts, "stop_reason": stop}
        if not approve:
            messages = [*state["messages"], step5.rejection_message(findings)]
            return {**counts, "messages": messages, "stop_reason": ""}
        last_stage = run.stage > run.change_requests
        return {**counts, "stop_reason": "done_verified" if last_stage else STAGE_VERIFIED}

    return verify


def hand_over_node(run: Run) -> Any:
    def hand_over(state: State) -> dict[str, Any]:
        finished = run.stage
        reply, _, stop = run.call_model([*state["messages"], NOTE_REQUEST], tool_choice="none")
        if reply is None:  # a cap was hit (or the API failed): stop cleanly
            return {"stop_reason": stop}
        note = str(reply.message.get("content") or "").strip() or "(no note)"
        notes = [*state["notes"], note]
        arrival = release_next(run)
        assert arrival is not None  # verify sends only stages before the last one here
        brief = brief_message(notes, str(arrival["content"]))
        run.log.tool(
            {
                "turn": run.budget.turns,
                "tool": "_hand_over",
                "stage": finished,
                "worker": state["workers"] + 1,
                "note": clip(note),
            }
        )
        return {
            "messages": [*step3.start_messages(run), brief],
            "notes": notes,
            "brief": brief,
            "workers": state["workers"] + 1,
            "stop_reason": "",
        }

    return hand_over


def feature_hand_over_node(run: Run, features: list[str]) -> Any:
    """Vague task: the worker's feature is done; its note, then a new worker for the next."""

    def hand_over(state: State) -> dict[str, Any]:
        finished = state["workers"]
        request = [*state["messages"], FEATURE_NOTE_REQUEST]
        reply, _, stop = run.call_model(request, tool_choice="none")
        if reply is None:  # a cap was hit (or the API failed): stop cleanly
            return {"stop_reason": stop}
        note = str(reply.message.get("content") or "").strip() or "(no note)"
        notes = [*state["notes"], note]
        brief = feature_brief(notes, features, finished + 1)
        run.log.tool(
            {
                "turn": run.budget.turns,
                "tool": "_hand_over",
                "feature": finished,
                "worker": finished + 1,
                "note": clip(note),
            }
        )
        return {
            "messages": [*step3.start_messages(run), brief],
            "notes": notes,
            "brief": brief,
            "workers": finished + 1,
            "stop_reason": "",
        }

    return hand_over


def after_feature_stop(features: list[str]) -> Any:
    """Vague task: a worker's stop hands over to the next feature, or after the last one goes
    to the verifier."""

    def route(state: State) -> str:
        if state["stop_reason"] == "done_unverified":
            return "hand_over" if state["workers"] < len(features) else "verify"
        return step2.after_check(state)

    return route


def after_verify(state: State) -> str:
    if state["stop_reason"] == STAGE_VERIFIED:
        return "hand_over"
    return END if state["stop_reason"] else "manage_context"


def after_hand_over(state: State) -> str:
    return END if state["stop_reason"] else "manage_context"


def build_graph(run: Run, features: list[str] | None = None) -> Any:
    """features: the vague task's feature titles, one worker each (None: the staged task)."""
    graph = StateGraph(State)
    graph.add_node("manage_context", manage_context_node(run))
    graph.add_node("model", step3.model_node(run))
    graph.add_node("tools", step1.tools_node(run))
    graph.add_node("check_tests", step2.check_tests_node(run, release=False))
    graph.add_node("verify", verify_node(run))
    hand_over = hand_over_node(run) if features is None else feature_hand_over_node(run, features)
    graph.add_node("hand_over", hand_over)
    after_check = step5.after_check if features is None else after_feature_stop(features)
    graph.add_edge(START, "manage_context")
    graph.add_conditional_edges("manage_context", step4.after_manage, ["model", END])
    graph.add_conditional_edges(
        "model",
        step2.after_model,
        {"tools": "tools", "model": "manage_context", "check_tests": "check_tests", END: END},
    )
    graph.add_edge("tools", "manage_context")
    graph.add_conditional_edges(
        "check_tests",
        after_check,
        {"model": "manage_context", "verify": "verify", "hand_over": "hand_over", END: END},
    )
    graph.add_conditional_edges("verify", after_verify, ["manage_context", "hand_over", END])
    graph.add_conditional_edges("hand_over", after_hand_over, ["manage_context", END])
    return graph.compile()


def run_step(run: Run) -> dict[str, Any]:
    stop, extra = step3.prepare(run, 6)
    if stop:
        return run.write_summary(stop, [], extra)
    step5.keep_scratch_out_of_git(run.workspace)
    messages = step3.start_messages(run)
    features: list[str] | None = None
    brief: Message | None = None
    if planner.is_vague(run):
        features = [f["title"] for f in planner.features_from_spec_md(run.workspace)]
        features = features or [WHOLE_SPEC]
        brief = feature_brief([], features, 1)
        messages = [*messages, brief]
        extra["features"] = len(features)
    start: State = {
        "messages": messages,
        "stop_reason": "",
        "resets": 0,
        "verifications": 0,
        "approvals": 0,
        "notes": [],
        "brief": brief,
        "workers": 1,
    }
    limit = 4 * run.config.caps.max_turns + 10  # a turn is at most four graph steps
    final = build_graph(run, features).invoke(start, {"recursion_limit": limit})
    extra = {
        **extra,
        "context_resets": final["resets"],
        "verifications": final["verifications"],
        "approvals": final["approvals"],
        "workers": final["workers"],
        "handoff_notes": [clip(note) for note in final["notes"]],
    }
    return run.write_summary(final["stop_reason"], final["messages"], extra)
