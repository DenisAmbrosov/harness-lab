"""Step 5: a separate verifier. Step 4 plus one part: "done" needs a second opinion.

    START -> manage_context -> model -> (tool calls?) -> tools -> manage_context
                                     -> (no tool calls) -> check_tests -> (fail) -> manage_context
                                                           check_tests -> (all pass) -> verify
                                                                verify -> (approve) -> END
                                                                verify -> (reject) -> manage_context

When the builder stops and the visible tests pass, a verifier runs: the same model with the same
tools and sandbox, in a fresh context, with the contract as its system prompt. It is step 1's
loop with another prompt and one more tool, submit_verdict (the builder never gets it). It may
write scratch files under .verify/ only; afterwards the harness restores (git) any other file it
changed and deletes .verify/. Calling submit_verdict ends the verification. A reply without
tool calls gets one reminder; a second one ends it without a verdict, which is a rejection.
Its calls share the run's caps and have their own cap per verification. When that cap is
reached without a verdict, the harness makes one more call that forces submit_verdict
(tool_choice); if that call brings no valid verdict either, it is a rejection.

In a staged task an approval releases the next change request (if any) and the builder goes on.

V5, the vague task: V4 plus this verifier, called at the builder's own stop (there are no
tests). Its system prompt is the contract: BRIEF.md's request and SPEC.md's acceptance criteria,
copied in by the harness; it never sees the builder's reasoning. It must run the city end to end
through the interface for a full year on the main map and check every criterion and the brief's
invariants on every day. A rejection sends the findings back to the builder. Sources: Anthropic
workshop (the evaluator uses the running app and grades against the contract), Factory (the
validators never saw the code, so they are adversarial by design; validation tests behavior end
to end), Osmani, how the Claude Code team thinks about verification (Nov 16, 2026: end to end
first, then properties that must always hold).
"""

from __future__ import annotations

import json
import shutil
from dataclasses import replace
from pathlib import Path
from typing import Any

from langgraph.graph import END, START, StateGraph

from harness.core.context import Message
from harness.core.model import forced_tool
from harness.core.run import Run
from harness.core.runlog import clip
from harness.core.staging import release_next
from harness.core.tools import VERDICT_TOOL, VERIFIER_TOOL_SCHEMAS
from harness.core.workspace import commit_if_changed, git
from harness.steps import planner
from harness.steps import step1_naive as step1
from harness.steps import step2_keep_going as step2
from harness.steps import step3_state_on_disk as step3
from harness.steps import step4_context_reset as step4


class State(step4.State):
    verifications: int
    approvals: int


SCRATCH = ".verify"
VERIFIER_PROMPT = (
    "You are a verifier. Another agent built the engine described in spec/ in this workspace."
    " Check the work, do not fix it. Read spec/. Run the visible tests"
    " (`python -m pytest visible_tests -q`). Then write and run your own quick checks of the"
    " spec's invariants and rules. Put every scratch file under .verify/ and edit no other file."
    " When you are done, call submit_verdict: approve true or false, and findings, a list of"
    " short findings."
)
VERIFIER_PROMPT_VAGUE = (
    "You are a verifier. Another agent built the city simulation that BRIEF.md asks for in this"
    " workspace. Check the work, do not fix it. The interface is in spec_vague/INTERFACE.md."
    " Your contract is the acceptance criteria below. Run the city end to end through the"
    " interface: load the main map (spec_vague/maps/main/), run a full year (365 days), and"
    " check every criterion on what happens, and that what the brief says must always hold"
    " holds on every day. Unit tests are not enough. Put every scratch file under .verify/ and"
    " edit no other file. When you are done, call submit_verdict: approve true only if every"
    " criterion holds, and findings, a list of short findings."
)
VERDICT_REMINDER: Message = {
    "role": "user",
    "content": "Give your verdict by calling submit_verdict.",
}
VERDICT_FORCED: Message = {
    "role": "user",
    "content": "Your checking budget is used up. Give your verdict now by calling submit_verdict.",
}
VERDICT_REFUSED = (
    "submit_verdict needs a boolean `approve` and a list of strings `findings`."
    " Nothing was recorded."
)
NO_VERDICT = "verifier gave no verdict"
VERIFIER_TURN_CAP = "cap_verifier_turns"
VERDICT_GIVEN = "verdict_given"
# How a verification may end without ending the run (anything else is a run cap or an API error).
VERIFICATION_ENDS = (VERDICT_GIVEN, "no_tool_calls", VERIFIER_TURN_CAP)


class VerifierState(step1.State):
    verdict: tuple[bool, list[str]] | None
    reminded: bool


def read_verdict(arguments: str) -> tuple[bool, list[str]] | None:
    """The submit_verdict arguments as (approve, findings), or None if they are malformed."""
    try:
        args = json.loads(arguments or "{}")
    except json.JSONDecodeError:
        return None
    if not isinstance(args, dict) or not isinstance(args.get("approve"), bool):
        return None
    findings = args.get("findings", [])
    if not isinstance(findings, list) or not all(isinstance(f, str) for f in findings):
        return None
    return args["approve"], findings


def verifier_tools_node(run: Run) -> Any:
    """step 1's tools, except submit_verdict: a valid call ends the verification (other calls
    in the same reply are not run), a malformed one gets a refusal and the verifier goes on."""
    inner = step1.tools_node(run)

    def tools(state: VerifierState) -> dict[str, Any]:
        calls = state["messages"][-1].get("tool_calls") or []
        verdicts = [c for c in calls if c["function"]["name"] == VERDICT_TOOL]
        if not verdicts:
            return inner(state)
        arguments = verdicts[0]["function"].get("arguments", "")
        verdict = read_verdict(arguments)
        log = {"turn": run.budget.turns, "tool": VERDICT_TOOL, "args": clip(arguments)}
        run.log.tool({**log, "ok": verdict is not None, "arg_error": verdict is None})
        if verdict is not None:
            return {"verdict": verdict, "stop_reason": VERDICT_GIVEN}
        run.totals.tool_arg_errors += 1
        results: list[Message] = [
            {
                "role": "tool",
                "tool_call_id": c["id"],
                "content": VERDICT_REFUSED
                if c in verdicts
                else "Not run: the verdict was refused.",
            }
            for c in calls
        ]
        return {"messages": [*state["messages"], *results]}

    return tools


def remind_node(state: VerifierState) -> dict[str, Any]:
    """The verifier stopped without a verdict: one factual reminder, then it goes on."""
    return {"messages": [*state["messages"], VERDICT_REMINDER], "reminded": True, "stop_reason": ""}


def after_verifier_model(state: VerifierState) -> str:
    if state["stop_reason"] == "no_tool_calls" and not state["reminded"]:
        return "remind"
    return step1.after_model(state)


def after_verifier_tools(state: VerifierState) -> str:
    return END if state["stop_reason"] else "model"


def build_verifier_graph(verifier: Run) -> Any:
    """step 1's loop with the verdict tool and the one reminder."""
    graph = StateGraph(VerifierState)
    graph.add_node("model", step1.model_node(verifier))
    graph.add_node("tools", verifier_tools_node(verifier))
    graph.add_node("remind", remind_node)
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", after_verifier_model, ["tools", "model", "remind", END])
    graph.add_conditional_edges("tools", after_verifier_tools, ["model", END])
    graph.add_edge("remind", "model")
    return graph.compile()


def forced_verdict(
    verifier: Run, messages: list[Message]
) -> tuple[str, tuple[bool, list[str]] | None]:
    """The verifier reached its turn cap without a verdict: one last call that must call
    submit_verdict. Returns (stop reason, verdict or None). The call counts against the run's
    caps; a run cap or an API error comes back as the stop reason."""
    request = [*messages, VERDICT_FORCED]
    reply, _, stop = verifier.call_model(request, tool_choice=forced_tool(VERDICT_TOOL))
    if reply is None:
        return stop, None
    calls = reply.message.get("tool_calls") or []
    verdicts = [c for c in calls if c["function"]["name"] == VERDICT_TOOL]
    if not verdicts:
        return VERIFIER_TURN_CAP, None
    arguments = verdicts[0]["function"].get("arguments", "")
    verdict = read_verdict(arguments)
    log = {"turn": verifier.budget.turns, "tool": VERDICT_TOOL, "args": clip(arguments)}
    verifier.log.tool(
        {**log, "ok": verdict is not None, "arg_error": verdict is None, "forced": True}
    )
    if verdict is None:
        verifier.totals.tool_arg_errors += 1
        return VERIFIER_TURN_CAP, None
    return VERDICT_GIVEN, verdict


def rejection_message(findings: list[str]) -> Message:
    listed = "; ".join(f.strip().rstrip(".") for f in findings) or "no findings given"
    return {
        "role": "user",
        "content": f"A separate verifier rejected the work: {listed}. Continue.",
    }


def restore_workspace(run: Run, base: str) -> list[str]:
    """Undo every change outside .verify/ since `base`, delete .verify/. Returns changed paths."""
    ws = run.workspace
    tracked = git(ws, "diff", "--name-only", base).splitlines()
    untracked = git(ws, "ls-files", "--others", "--exclude-standard").splitlines()
    changed = sorted({*tracked, *untracked})
    if changed:
        git(ws, "reset", "-q", "--hard", base)
        git(ws, "clean", "-fdq")
    shutil.rmtree(ws / SCRATCH, ignore_errors=True)
    return changed


def verifier_start(run: Run) -> list[Message]:
    """The verifier's fresh context: the contract, nothing from the builder."""
    if planner.is_vague(run):
        criteria = planner.acceptance_criteria(run.workspace)
        system = f"{VERIFIER_PROMPT_VAGUE}\n\nAcceptance criteria (from SPEC.md):\n\n{criteria}"
        return [
            {"role": "system", "content": system},
            {"role": "user", "content": step1.FIRST_MESSAGE_NO_TESTS},
        ]
    return [
        {"role": "system", "content": VERIFIER_PROMPT},
        {"role": "user", "content": step1.FIRST_MESSAGE},
    ]


def is_verifier(messages: list[Message]) -> bool:
    """These messages are a verifier's context (for tests and logs)."""
    system = str(messages[0].get("content") or "") if messages else ""
    return system == VERIFIER_PROMPT or system.startswith(VERIFIER_PROMPT_VAGUE)


def run_verifier(
    run: Run, number: int, start_messages: list[Message] | None = None, label: str = "verifier"
) -> tuple[str, bool, list[str]]:
    """One verification. Returns (stop reason of the verifier's loop, approve, findings).
    start_messages: another checker's fresh context (the reviewer in harness/steps/review.py)."""
    commit_if_changed(run.workspace, "before verification")  # normally nothing to commit
    base = git(run.workspace, "rev-parse", "HEAD")
    commits_before = len(run.totals.commits)
    verifier = replace(
        run,
        log=run.log.tagged(label),
        tracer=run.tracer.child(f"{label} {number}"),
        tool_schemas=list(VERIFIER_TOOL_SCHEMAS),
    )
    start: VerifierState = {
        "messages": start_messages or verifier_start(run),
        "stop_reason": "",
        "verdict": None,
        "reminded": False,
    }
    cap = run.config.verifier.max_turns
    with run.budget.turn_cap(cap, VERIFIER_TURN_CAP):
        final = build_verifier_graph(verifier).invoke(start, {"recursion_limit": 2 * cap + 12})
    stop, verdict = final["stop_reason"], final["verdict"]
    if stop == VERIFIER_TURN_CAP and verdict is None:  # out of turns, still checking
        stop, verdict = forced_verdict(verifier, final["messages"])
    approve, findings = verdict or (False, [NO_VERDICT])
    changed = restore_workspace(run, base)
    if changed:
        del run.totals.commits[commits_before:]  # undone by the restore
        verifier.log.tool(
            {"turn": run.budget.turns, "tool": "_verifier_restore", "restored": changed}
        )
    verifier.tracer.close({"approve": approve, "findings": findings, "restored": changed})
    return stop, approve, findings


def verify_node(run: Run) -> Any:
    def verify(state: State) -> dict[str, Any]:
        number = state["verifications"] + 1
        stop, approve, findings = run_verifier(run, number)
        counts = {"verifications": number, "approvals": state["approvals"] + approve}
        if stop not in VERIFICATION_ENDS:  # a run cap or an API error
            return {**counts, "stop_reason": stop}
        if approve:
            arrival = release_next(run)
            if arrival:  # the next change request: the builder goes on
                return {**counts, "messages": [*state["messages"], arrival], "stop_reason": ""}
            return {**counts, "stop_reason": "done_verified"}
        messages = [*state["messages"], rejection_message(findings)]
        return {**counts, "messages": messages, "stop_reason": ""}

    return verify


def after_check(state: State) -> str:
    # The builder's check passed (vague task: the builder's own stop): verify it.
    if state["stop_reason"] in ("done_tests_pass", "done_unverified"):
        return "verify"
    return step2.after_check(state)


def after_verify(state: State) -> str:
    return END if state["stop_reason"] else "manage_context"


def build_graph(run: Run) -> Any:
    graph = StateGraph(State)
    graph.add_node("manage_context", step4.manage_context_node(run))
    graph.add_node("model", step3.model_node(run))
    graph.add_node("tools", step1.tools_node(run))
    graph.add_node("check_tests", step2.check_tests_node(run, release=False))
    graph.add_node("verify", verify_node(run))
    graph.add_edge(START, "manage_context")
    graph.add_conditional_edges("manage_context", step4.after_manage, ["model", END])
    graph.add_conditional_edges(
        "model",
        step2.after_model,
        {"tools": "tools", "model": "manage_context", "check_tests": "check_tests", END: END},
    )
    graph.add_edge("tools", "manage_context")
    graph.add_conditional_edges(
        "check_tests", after_check, {"model": "manage_context", "verify": "verify", END: END}
    )
    graph.add_conditional_edges("verify", after_verify, ["manage_context", END])
    return graph.compile()


def keep_scratch_out_of_git(workspace: Path) -> None:
    """.verify/ is ignored through .git/info/exclude, so the verifier's scratch files are never
    committed and the builder's files (.gitignore included) stay as they are."""
    exclude = workspace / ".git" / "info" / "exclude"
    exclude.parent.mkdir(exist_ok=True)
    with exclude.open("a") as f:
        f.write(f"{SCRATCH}/\n")


def run_step(run: Run) -> dict[str, Any]:
    stop, extra = step3.prepare(run, 5)
    if stop:
        return run.write_summary(stop, [], extra)
    keep_scratch_out_of_git(run.workspace)
    start: State = {
        "messages": step3.start_messages(run),
        "stop_reason": "",
        "resets": 0,
        "verifications": 0,
        "approvals": 0,
    }
    limit = 4 * run.config.caps.max_turns + 10  # a turn is at most four graph steps
    final = build_graph(run).invoke(start, {"recursion_limit": limit})
    extra = {
        **extra,
        "context_resets": final["resets"],
        "verifications": final["verifications"],
        "approvals": final["approvals"],
    }
    return run.write_summary(final["stop_reason"], final["messages"], extra)
