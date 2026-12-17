"""Optional tracing to Langfuse Cloud (`--langfuse`). Off by default.

Run calls the tracer explicitly around every model call and every tool call. The tracer only
reads what Run already has: it never changes the messages, the tools or their order, so a
traced run and an untraced run look the same to the agent.

    trace (named after the run)
      model  turn 1   generation: model, tokens, cost
      tool   write_file   input: args, output: result (clipped)
      model  turn 2
      ...
      verifier 1      a child span (step 5): its own model and tool spans nest under it
"""

from __future__ import annotations

import copy
import os
from pathlib import Path
from typing import Any

from harness.core.context import Message
from harness.core.model import ModelReply
from harness.core.runlog import clip

TRACE_TEXT_CHARS = 2_000  # every text sent to Langfuse is clipped to this


class NoTracer:
    """The default: does nothing."""

    trace_id: str | None = None

    def start_model(self, turn: int, messages: list[Message]) -> Any:
        return None

    def end_model(
        self, handle: Any, reply: ModelReply | None, cost_usd: float, error: str = ""
    ) -> None:
        pass

    def start_tool(self, turn: int, name: str, arguments: str) -> Any:
        return None

    def end_tool(self, handle: Any, output: str, ok: bool) -> None:
        pass

    def child(self, name: str) -> NoTracer:
        return self

    def close(self, output: dict[str, Any]) -> None:
        pass

    def finish(self, summary: dict[str, Any]) -> None:
        pass


def read_env_value(env_file: Path, name: str) -> str | None:
    """One variable from .env, else from the process env. Never print or log the result."""
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            key, sep, value = line.strip().partition("=")
            if sep and key.strip() == name:
                return value.strip().strip("'\"") or None
    return os.environ.get(name) or None


def langfuse_settings(env_file: Path) -> dict[str, str]:
    """public_key, secret_key, base_url. A missing one fails with its name, never a value."""
    public = read_env_value(env_file, "LANGFUSE_PUBLIC_KEY")
    secret = read_env_value(env_file, "LANGFUSE_SECRET_KEY")
    base_url = read_env_value(env_file, "LANGFUSE_BASE_URL") or read_env_value(
        env_file, "LANGFUSE_HOST"
    )
    missing = [
        name
        for name, value in [
            ("LANGFUSE_PUBLIC_KEY", public),
            ("LANGFUSE_SECRET_KEY", secret),
            ("LANGFUSE_BASE_URL (or LANGFUSE_HOST)", base_url),
        ]
        if not value
    ]
    if missing:
        raise RuntimeError(f"--langfuse needs {', '.join(missing)} in .env")
    assert public and secret and base_url
    return {"public_key": public, "secret_key": secret, "base_url": base_url}


def _message_text(msg: Message) -> dict[str, Any]:
    """A message as Langfuse shows it: role, clipped text, tool calls with clipped args."""
    out: dict[str, Any] = {"role": msg.get("role"), "content": clip(str(msg.get("content") or ""))}
    calls = msg.get("tool_calls") or []
    if calls:
        out["tool_calls"] = [
            {
                "name": c["function"]["name"],
                "arguments": clip(c["function"].get("arguments", ""), TRACE_TEXT_CHARS),
            }
            for c in calls
        ]
    return out


class LangfuseTracer:
    """One trace per run: a root span named after the run, a generation per model call and a
    tool span per tool call under it."""

    def __init__(self, run_name: str, model_id: str, env_file: Path) -> None:
        from langfuse import Langfuse  # imported here so runs without --langfuse never need it

        keys = langfuse_settings(env_file)
        self.client = Langfuse(
            public_key=keys["public_key"], secret_key=keys["secret_key"], base_url=keys["base_url"]
        )
        self.model_id = model_id
        self.trace_id: str | None = self.client.create_trace_id()
        self.root = self.client.start_observation(
            trace_context={"trace_id": self.trace_id},
            name=run_name,
            as_type="agent",
            metadata={"model": model_id},
        )

    def start_model(self, turn: int, messages: list[Message]) -> Any:
        # The newest two messages (what changed since the last call), not the whole history.
        return self.root.start_observation(
            name=f"model turn {turn}",
            as_type="generation",
            model=self.model_id,
            input={
                "messages_sent": len(messages),
                "newest": [_message_text(m) for m in messages[-2:]],
            },
            metadata={"turn": turn},
        )

    def end_model(
        self, handle: Any, reply: ModelReply | None, cost_usd: float, error: str = ""
    ) -> None:
        if reply is None:
            handle.update(level="ERROR", status_message=clip(error, 300))
        else:
            u = reply.usage
            handle.update(
                output=_message_text(reply.message),
                usage_details={
                    "input": max(u.prompt_tokens - u.cached_tokens, 0),
                    "input_cache_read": u.cached_tokens,
                    "output": u.completion_tokens,
                },
                cost_details={"total": cost_usd},
                metadata={"finish_reason": reply.finish_reason},
            )
        handle.end()

    def start_tool(self, turn: int, name: str, arguments: str) -> Any:
        return self.root.start_observation(
            name=name,
            as_type="tool",
            input=clip(arguments, TRACE_TEXT_CHARS),
            metadata={"turn": turn},
        )

    def end_tool(self, handle: Any, output: str, ok: bool) -> None:
        handle.update(output=clip(output, TRACE_TEXT_CHARS), level="DEFAULT" if ok else "WARNING")
        handle.end()

    def child(self, name: str) -> LangfuseTracer:
        """A tracer whose spans nest under a new span `name` (one verification, say)."""
        span = copy.copy(self)
        span.root = self.root.start_observation(name=name, as_type="agent")
        return span

    def close(self, output: dict[str, Any]) -> None:
        """End a child's span."""
        self.root.update(output=output)
        self.root.end()

    def finish(self, summary: dict[str, Any]) -> None:
        keys = ("stop_reason", "turns", "cost_usd", "prompt_tokens", "completion_tokens")
        self.root.update(output={k: summary.get(k) for k in keys})
        self.root.end()
        self.client.flush()
