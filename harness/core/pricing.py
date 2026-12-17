"""Cost of a call: OpenRouter's reported cost, else listed prices x tokens."""

from __future__ import annotations

import json
import urllib.request
from typing import Any

from harness.core.config import ModelConfig, Prices

ENDPOINTS_URL = "https://openrouter.ai/api/v1/models/{id}/endpoints"  # public, no key


def _per_million(value: Any) -> float:
    return float(value or 0) * 1_000_000


def prices_from_endpoints(data: dict[str, Any], provider_order: list[str]) -> Prices:
    """Pick the pinned provider's prices; if it is not listed, take the most expensive endpoint."""
    endpoints = data["data"]["endpoints"]

    def to_prices(ep: dict[str, Any]) -> Prices:
        p = ep["pricing"]
        return Prices(
            input=_per_million(p.get("prompt")),
            output=_per_million(p.get("completion")),
            cache_read=_per_million(p.get("input_cache_read") or p.get("prompt")),
        )

    for slug in (s.lower() for s in provider_order[:1]):  # the first provider is the one used
        for ep in endpoints:
            tag = str(ep.get("tag", "")).lower()
            if tag == slug or tag.startswith(slug + "/"):
                return to_prices(ep)
    return max((to_prices(ep) for ep in endpoints), key=lambda p: p.input + p.output)


def fetch_prices(model: ModelConfig) -> Prices:
    """Fetched once per run, before the first call."""
    url = ENDPOINTS_URL.format(id=model.id)
    with urllib.request.urlopen(url, timeout=30) as resp:  # noqa: S310 (fixed https URL)
        data = json.load(resp)
    return prices_from_endpoints(data, model.provider_order)


def cost_from_tokens(prices: Prices, prompt: int, completion: int, cached: int) -> float:
    uncached = max(prompt - cached, 0)
    return (
        uncached * prices.input + cached * prices.cache_read + completion * prices.output
    ) / 1_000_000


def worst_case_call_cost(prices: Prices, prompt_tokens: int, max_tokens: int) -> float:
    """Upper bound for the next call: no cache hits, full max_tokens of output."""
    return cost_from_tokens(prices, prompt_tokens, max_tokens, 0)
