"""Model clients: OpenRouter (real, paid) and a scripted fake (no network)."""

from __future__ import annotations

import copy
import json
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from harness.core.config import ModelConfig
from harness.core.context import Message, estimate_tokens

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


# "none" (text only), or {"type": "function", "function": {"name": ...}} to force one tool.
ToolChoice = str | dict[str, Any]


@dataclass(frozen=True)
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_tokens: int = 0
    cost_usd: float | None = None  # as reported by OpenRouter; None if missing


@dataclass(frozen=True)
class ModelReply:
    message: Message  # assistant message in OpenAI chat format
    usage: Usage
    latency_s: float
    finish_reason: str | None = None


class ModelClient(Protocol):
    def complete(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]],
        tool_choice: ToolChoice | None = None,
    ) -> ModelReply: ...


def read_api_key(env_file: Path) -> str:
    """OPENROUTER_API_KEY from .env (or the process env). Never print or log the result."""
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            key, sep, value = line.strip().partition("=")
            if sep and key.strip() == "OPENROUTER_API_KEY":
                return value.strip().strip("'\"")
    key = os.environ.get("OPENROUTER_API_KEY", "")
    if not key:
        raise RuntimeError("OPENROUTER_API_KEY is not set in .env")
    return key


CACHE_CONTROL = {"type": "ephemeral"}  # 5-minute TTL


def uses_explicit_caching(model: ModelConfig) -> bool:
    """Anthropic models on OpenRouter cache only at explicit cache_control breakpoints.
    Other providers (e.g. Parasail for Qwen3) cache automatically and get no breakpoints,
    unless the config asks for them (`cache_control: true`, e.g. Alibaba for Qwen4)."""
    if model.cache_control is not None:
        return model.cache_control
    return model.id.startswith("anthropic/")


def _mark(msg: Message) -> None:
    """Put a breakpoint on the message's last text block. The text itself is unchanged."""
    content = msg.get("content")
    if isinstance(content, str):
        if content:  # empty text blocks are rejected, so an empty message gets no breakpoint
            msg["content"] = [{"type": "text", "text": content, "cache_control": CACHE_CONTROL}]
    elif isinstance(content, list) and content and content[-1].get("type") == "text":
        content[-1]["cache_control"] = CACHE_CONTROL


def with_cache_breakpoints(messages: list[Message]) -> list[Message]:
    """A copy with two breakpoints: the system prompt and the last message, so the whole
    history up to this turn is cached and read back next turn (Anthropic allows four)."""
    out = copy.deepcopy(messages)
    if out and out[0].get("role") == "system":
        _mark(out[0])
    if len(out) > 1:
        _mark(out[-1])
    return out


def request_body(
    model: ModelConfig,
    messages: list[Message],
    tools: list[dict[str, Any]],
    tool_choice: ToolChoice | None = None,
) -> dict[str, Any]:
    """Keyword arguments for chat.completions.create. tool_choice is sent only when set."""
    if uses_explicit_caching(model):
        messages = with_cache_breakpoints(messages)
    choice = {"tool_choice": tool_choice} if tool_choice else {}
    return {
        **choice,
        "model": model.id,
        "messages": messages,
        "tools": tools,
        "temperature": model.temperature,
        "max_tokens": model.max_tokens,
        "extra_body": {
            "provider": {
                "order": model.provider_order,
                "allow_fallbacks": model.allow_fallbacks,
            },
            "usage": {"include": True},
        },
    }


class OpenRouterClient:
    """OpenAI-compatible chat completions on OpenRouter, provider pinned, no fallbacks."""

    def __init__(self, model: ModelConfig, api_key: str) -> None:
        from openai import OpenAI  # imported here so dry runs and tests never need it

        self.model = model
        self._client = OpenAI(base_url=OPENROUTER_BASE_URL, api_key=api_key, max_retries=3)

    def complete(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]],
        tool_choice: ToolChoice | None = None,
    ) -> ModelReply:
        start = time.monotonic()
        body = request_body(self.model, messages, tools, tool_choice)
        resp = self._client.chat.completions.create(**body)
        latency = time.monotonic() - start
        choice = resp.choices[0]
        msg = choice.message
        message: Message = {"role": "assistant", "content": msg.content or ""}
        if msg.tool_calls:
            message["tool_calls"] = [tc.model_dump(exclude_none=True) for tc in msg.tool_calls]
        u = resp.usage
        usage = Usage()
        if u is not None:
            details = u.prompt_tokens_details
            cost = getattr(u, "cost", None)
            usage = Usage(
                prompt_tokens=u.prompt_tokens,
                completion_tokens=u.completion_tokens,
                cached_tokens=(details.cached_tokens or 0) if details else 0,
                cost_usd=float(cost) if cost is not None else None,
            )
        return ModelReply(message, usage, latency, choice.finish_reason)


def forced_tool(name: str) -> dict[str, Any]:
    """tool_choice that makes the model call this one function (OpenAI format)."""
    return {"type": "function", "function": {"name": name}}


def tool_call(call_id: str, name: str, **args: Any) -> dict[str, Any]:
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(args)},
    }


class ScriptedModel:
    """Fake model for --dry-run and tests: returns scripted replies, no network, no cost.

    `script` returns the next assistant message given the turn index (0-based).
    """

    def __init__(
        self,
        script: Callable[[int], Message],
        usage: Usage | Callable[[int], Usage] | None = None,
        on_call: Callable[[], None] | None = None,
        finish: Callable[[int], str] | None = None,
    ) -> None:
        self.script = script
        self.finish = finish  # finish_reason per turn; default "stop"
        self.usage = usage  # default: prompt_tokens = the chars/4 estimate, so the ratio is 1
        self.on_call = on_call
        self.calls = 0
        self.seen: list[list[Message]] = []
        self.tool_choices: list[ToolChoice | None] = []
        self.tool_names: list[list[str]] = []  # the tools offered on each call

    def complete(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]],
        tool_choice: ToolChoice | None = None,
    ) -> ModelReply:
        self.seen.append(list(messages))
        self.tool_choices.append(tool_choice)
        self.tool_names.append([t["function"]["name"] for t in tools])
        message = self.script(self.calls)
        finish = self.finish(self.calls) if self.finish else "stop"
        self.calls += 1
        if self.on_call:
            self.on_call()
        if self.usage is None:
            usage = Usage(estimate_tokens(messages), completion_tokens=20, cost_usd=0.0)
        elif callable(self.usage):
            usage = self.usage(self.calls - 1)
        else:
            usage = self.usage
        return ModelReply(message, usage, 0.0, finish)


def dry_run_script(turn: int) -> Message:
    """Turn 0: write a trivial file. Turn 1: run a shell command. Turn 2: stop."""
    if turn == 0:
        call = tool_call("call_0", "write_file", path="hello.py", content="print('hello')\n")
        return {"role": "assistant", "content": "", "tool_calls": [call]}
    if turn == 1:
        call = tool_call("call_1", "run_shell", command="cat hello.py && ls")
        return {"role": "assistant", "content": "", "tool_calls": [call]}
    return {"role": "assistant", "content": "Done."}
