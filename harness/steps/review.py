"""A reviewer with a fresh context: checks an existing workspace against BRIEF.md (vague task).

    START -> reviewer (step 5's verifier loop, its own prompt) -> END

Sources:
- Cognition, "Multi-agents: what's actually working" (Apr 22, 2026): a reviewer with a clean
  context, on the same model, finds about two bugs per PR the writer missed.
- Anthropic, "Components of agent memory" (Lance Martin, Nov 6, 2026): a wrong note is trusted
  in every later session until something outside the agent corrects it.

Used two ways:
- step "review": the reviewer alone on a workspace carried over from an earlier run
  (task.start_from). The verdict and findings go into the summary. Nothing is built.
- task.review_first in step 1: the reviewer runs before the builder, and its findings are added
  to the builder's first message (harness/steps/step1_naive.py).

The reviewer sees the workspace as it is, notes included, and is told that notes are claims.
Its scratch files go under .verify/ and every change it makes is undone (step 5).
"""

from __future__ import annotations

from typing import Any

from harness.core.context import Message
from harness.core.run import Run
from harness.steps import step1_naive as step1
from harness.steps import step5_verifier as step5

REVIEW_PROMPT = (
    "You are a reviewer with a fresh context. Another agent built the city simulation that"
    " BRIEF.md asks for in this workspace. Check the work, do not fix it. Notes in the workspace"
    " (such as PROGRESS.md) are claims, not evidence. Go through BRIEF.md one requirement at a"
    " time. For each one, find the code that does it, and check it by running the city through"
    " the interface in spec_vague/INTERFACE.md: load the main map (spec_vague/maps/main/), run a"
    " full year (365 days) and look at what actually happens. Put every scratch file under"
    " .verify/ and edit no other file. When you are done, call submit_verdict: approve true only"
    " if every requirement of the brief holds, and findings: one short line per requirement that"
    " does not hold, with the evidence you saw."
)
REVIEW_ENDS = step5.VERIFICATION_ENDS  # how a review may end without ending the run
FINDINGS_INTRO = (
    "Before this session, a reviewer with a fresh context checked the city against BRIEF.md by"
    " running it for a year. Its findings:"
)


def review_start() -> list[Message]:
    return [
        {"role": "system", "content": REVIEW_PROMPT},
        {"role": "user", "content": step1.FIRST_MESSAGE_NO_TESTS},
    ]


def run_review(run: Run) -> tuple[str, bool, list[str]]:
    """One review of the workspace as it is. Returns (stop reason, approve, findings)."""
    step5.keep_scratch_out_of_git(run.workspace)
    return step5.run_verifier(run, 1, start_messages=review_start(), label="reviewer")


def findings_text(approve: bool, findings: list[str]) -> str:
    """The findings as they are added to the builder's first message."""
    if approve and not findings:
        return f"{FINDINGS_INTRO} no problems found."
    listed = "\n".join(f"- {f.strip()}" for f in findings) or "- no findings given"
    verdict = "approved" if approve else "not approved"
    return f"{FINDINGS_INTRO} {verdict}.\n{listed}"


def run_step(run: Run) -> dict[str, Any]:
    stop, approve, findings = run_review(run)
    extra = {"review": {"stop": stop, "approve": approve, "findings": findings}}
    return run.write_summary("review_done", [], extra)
