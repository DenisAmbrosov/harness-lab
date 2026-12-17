"""Shared pieces every step uses: one model call (caps, truncation, logging), one tool batch."""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from harness.core import stages
from harness.core.caps import Budget
from harness.core.config import Prices, RunConfig
from harness.core.context import (
    INITIAL_RATIO,
    Message,
    calibrated_ratio,
    drop_oldest,
    estimate_tokens,
)
from harness.core.model import ModelClient, ModelReply, ToolChoice
from harness.core.pricing import cost_from_tokens, worst_case_call_cost
from harness.core.runlog import RunLog, clip
from harness.core.tools import TOOL_SCHEMAS, Tools
from harness.core.tracing import LangfuseTracer, NoTracer
from harness.core.workspace import commit_if_changed


@dataclass
class Totals:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_tokens: int = 0
    commits: list[str] = field(default_factory=list)
    cut_off_replies: int = 0  # replies that ended at the output limit (finish_reason "length")
    tool_arg_errors: int = 0  # tool calls refused for bad JSON or missing arguments
    last_finish_reason: str | None = None
    token_ratio: float = INITIAL_RATIO  # real prompt_tokens / chars estimate, from the last call
    releases: list[dict[str, int]] = field(default_factory=list)  # {"cr": k, "turn": turn}
    stage_passed: int = 0  # highest stage whose visible tests passed at a stop check


FINAL_TEXT_CHARS = 2_000


def cut_off_note(max_tokens: int) -> Message:
    """The user message sent after a reply was cut off at the output limit. Facts only."""
    return {
        "role": "user",
        "content": (
            f"Your last reply was cut off at the output limit of {max_tokens} tokens,"
            " so nothing was executed. Write smaller pieces."
        ),
    }


def is_cut_off(reply: ModelReply, max_tokens: int) -> bool:
    """The reply hit the output limit. Some providers (Parasail, smoke run Dec 5) report
    finish_reason "tool_calls" for a cut-off tool call, so the token count counts too."""
    return reply.finish_reason == "length" or reply.usage.completion_tokens >= max_tokens


def after_cut_off(reply: ModelReply, max_tokens: int) -> list[Message]:
    """Messages to append instead of a cut-off reply: its text (if any, no partial tool calls)
    and the note. Partial tool calls are never executed and never sent back to the API."""
    text = str(reply.message.get("content") or "")
    kept: list[Message] = [{"role": "assistant", "content": text}] if text else []
    return [*kept, cut_off_note(max_tokens)]


@dataclass
class Run:
    """Everything a step's graph nodes need. Built by the CLI (or a test)."""

    name: str
    config: RunConfig
    model: ModelClient
    tools: Tools
    budget: Budget
    prices: Prices
    log: RunLog
    totals: Totals = field(default_factory=Totals)
    tracer: NoTracer | LangfuseTracer = field(default_factory=NoTracer)  # --langfuse
    repo_root: Path | None = None  # the source repo, for change requests; None: not staged
    # The tools offered to the model. Step 5's verifier adds submit_verdict; nobody else sees it.
    tool_schemas: list[dict[str, Any]] = field(default_factory=lambda: list(TOOL_SCHEMAS))

    @property
    def workspace(self) -> Path:
        return self.tools.workspace

    @property
    def change_requests(self) -> int:
        """How many change requests the task has (0: a one-stage task, and the vague task)."""
        if self.repo_root is None or self.config.task.mode == "vague":
            return 0
        return stages.change_requests(self.repo_root)

    @property
    def stage(self) -> int:
        """The stage the workspace is at: 1 plus the change requests released so far."""
        return 1 + len(self.totals.releases)

    def context_tokens(self, messages: list[Message]) -> int:
        """This history's size in the model's own tokens: chars estimate x the calibrated ratio."""
        estimate = estimate_tokens(messages, self.config.context.chars_per_token)
        return int(estimate * self.totals.token_ratio)

    def would_drop(self, messages: list[Message]) -> bool:
        """call_model would drop old messages from this history (same check, same ratio)."""
        ctx = self.config.context
        cut = drop_oldest(messages, ctx.max_tokens, ctx.chars_per_token, self.totals.token_ratio)
        return cut.dropped > 0

    def call_model(
        self, messages: list[Message], tool_choice: ToolChoice | None = None
    ) -> tuple[ModelReply | None, list[Message], str]:
        """Truncate, check caps, call the model, log. Returns (reply or None, kept msgs, stop).
        tool_choice "none" asks for text only (the tools stay defined, as the history needs);
        forced_tool(name) asks for a call of that tool."""
        ctx = self.config.context
        ratio = self.totals.token_ratio
        cut = drop_oldest(messages, ctx.max_tokens, ctx.chars_per_token, ratio)
        worst = worst_case_call_cost(self.prices, cut.tokens, self.config.model.max_tokens)
        stop = self.budget.stop_reason(worst)
        if stop:
            return None, cut.messages, stop
        turn = self.budget.turns + 1
        trace = self.tracer.start_model(turn, cut.messages)
        try:
            reply = self.model.complete(cut.messages, self.tool_schemas, tool_choice)
        except Exception as exc:  # API down, provider refused, bad response: stop, don't crash
            error = f"model_error: {type(exc).__name__}: {clip(str(exc), 300)}"
            self.tracer.end_model(trace, None, 0.0, error)
            return None, cut.messages, error
        u = reply.usage
        cost, source = u.cost_usd, "openrouter"
        if cost is None:
            cost = cost_from_tokens(
                self.prices, u.prompt_tokens, u.completion_tokens, u.cached_tokens
            )
            source = "price_list"
        self.budget.record_call(cost)
        self.tracer.end_model(trace, reply, cost)
        self.totals.prompt_tokens += u.prompt_tokens
        self.totals.completion_tokens += u.completion_tokens
        self.totals.cached_tokens += u.cached_tokens
        self.totals.last_finish_reason = reply.finish_reason
        self.totals.token_ratio = calibrated_ratio(u.prompt_tokens, cut.estimate, ratio)
        if is_cut_off(reply, self.config.model.max_tokens):
            self.totals.cut_off_replies += 1
        self.log.call(
            {
                "turn": turn,
                "prompt_tokens": u.prompt_tokens,
                "completion_tokens": u.completion_tokens,
                "cached_tokens": u.cached_tokens,
                "cost_usd": cost,
                "cost_source": source,
                "spent_usd": self.budget.spent_usd,
                "latency_s": round(reply.latency_s, 3),
                "context_tokens_est": cut.estimate,  # chars / chars_per_token
                "token_ratio_used": round(ratio, 4),
                "context_tokens_scaled": cut.tokens,  # estimate x ratio: what the cap checks
                "token_ratio_next": round(self.totals.token_ratio, 4),
                "context_messages": len(cut.messages),
                "truncated": cut.dropped > 0,
                "messages_dropped": cut.dropped,
                "finish_reason": reply.finish_reason,
                "cut_off": is_cut_off(reply, self.config.model.max_tokens),
                "tool_calls": len(reply.message.get("tool_calls") or []),
                "text": clip(str(reply.message.get("content") or "")),
            }
        )
        return reply, cut.messages, ""

    def run_tools(self, assistant: Message) -> list[Message]:
        """Run every tool call of one assistant message, then commit the workspace if it changed."""
        turn = self.budget.turns
        results: list[Message] = []
        for call in assistant.get("tool_calls") or []:
            fn = call["function"]
            start = time.monotonic()
            trace = self.tracer.start_tool(turn, fn["name"], fn.get("arguments", ""))
            res = self.tools.call(fn["name"], fn.get("arguments", "{}"))
            self.tracer.end_tool(trace, res.output, res.ok)
            if res.arg_error:
                self.totals.tool_arg_errors += 1
            self.log.tool(
                {
                    "turn": turn,
                    "tool": fn["name"],
                    "args": clip(fn.get("arguments", "")),
                    "ok": res.ok,
                    "arg_error": res.arg_error,
                    "duration_s": round(time.monotonic() - start, 3),
                    "output": clip(res.output),
                }
            )
            results.append({"role": "tool", "tool_call_id": call["id"], "content": res.output})
        sha = commit_if_changed(self.workspace, f"turn {turn}")
        if sha:
            self.totals.commits.append(sha)
            self.log.tool({"turn": turn, "tool": "_commit", "sha": sha})
        return results

    def write_summary(
        self, stop_reason: str, messages: list[Message], extra: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """extra: step-specific counts (context resets, verifications), added at the end."""
        summary = {
            "run_name": self.name,
            "workspace": str(self.workspace),
            "step": self.config.step,
            "model": asdict(self.config.model),
            "caps": asdict(self.config.caps),
            "stop_reason": stop_reason,
            "turns": self.budget.turns,
            "prompt_tokens": self.totals.prompt_tokens,
            "completion_tokens": self.totals.completion_tokens,
            "cached_tokens": self.totals.cached_tokens,
            "cache_hit_rate": round(self.totals.cached_tokens / self.totals.prompt_tokens, 4)
            if self.totals.prompt_tokens
            else 0.0,
            "cost_usd": round(self.budget.spent_usd, 6),
            "wall_time_s": round(self.budget.elapsed_minutes() * 60, 1),
            "cut_off_replies": self.totals.cut_off_replies,
            "tool_arg_errors": self.totals.tool_arg_errors,
            "last_finish_reason": self.totals.last_finish_reason,
            "final_text": clip(_final_text(messages), FINAL_TEXT_CHARS),
            "commits": self.totals.commits,
            "final_context_tokens_est": estimate_tokens(
                messages, self.config.context.chars_per_token
            ),
            "final_token_ratio": round(self.totals.token_ratio, 4),
            "langfuse_trace_id": self.tracer.trace_id,
            "visible_tests": self.config.task.visible_tests,
            "task_mode": self.config.task.mode,
            "change_requests": self.change_requests,
            "stage_released": self.stage,
            "stage_passed": self.totals.stage_passed,
            "releases": self.totals.releases,
            **(extra or {}),
        }
        self.log.summary(summary)
        return summary


def _final_text(messages: list[Message]) -> str:
    """Content of the last assistant message ("" if there is none)."""
    for msg in reversed(messages):
        if msg.get("role") == "assistant":
            return str(msg.get("content") or "")
    return ""
