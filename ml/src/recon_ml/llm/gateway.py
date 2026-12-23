"""Thread-safe LLM gateway with routing, caching, cost accounting, and daily budget (Module 21)."""
from __future__ import annotations

import hashlib
import os
import threading
import time
from collections import OrderedDict
from typing import Any

from recon_ml.llm.client import Reply, _load_dotenv


class BudgetExceeded(Exception):
    """Raised when the configured LLM budget has been exhausted."""


class Gateway:
    """Single entry point to LLM providers matching client.complete()."""

    def __init__(
        self,
        small: Any,
        strong: Any | None = None,
        prices: dict[str, tuple[float, float]] | None = None,
        budget: float | None = None,
        cache_max_entries: int | None = None,
        cache_ttl_seconds: float | None = None,
    ):
        self.small = small
        self.strong = strong or small
        price_in = float(os.environ.get("LLM_PRICE_IN", 0))
        price_out = float(os.environ.get("LLM_PRICE_OUT", 0))
        strong_in = float(os.environ.get("LLM_STRONG_PRICE_IN", price_in))
        strong_out = float(os.environ.get("LLM_STRONG_PRICE_OUT", price_out))
        self.prices = prices or {
            "small": (price_in, price_out),
            "strong": (strong_in, strong_out),
        }
        self.budget = budget if budget is not None else float(os.environ.get("LLM_DAILY_BUDGET", 1.0))
        self.spent = 0.0
        self.cache_max_entries = (
            cache_max_entries
            if cache_max_entries is not None
            else int(os.environ.get("LLM_CACHE_MAX_ENTRIES", 500))
        )
        self.cache_ttl_seconds = (
            cache_ttl_seconds
            if cache_ttl_seconds is not None
            else float(os.environ.get("LLM_CACHE_TTL_SECONDS", 3600))
        )
        if self.cache_max_entries < 0:
            raise ValueError("LLM cache maximum entries cannot be negative")
        if self.cache_ttl_seconds < 0:
            raise ValueError("LLM cache TTL cannot be negative")
        self.cache: OrderedDict[str, tuple[Reply, float]] = OrderedDict()
        self.calls: list[dict[str, Any]] = []
        self._lock = threading.Lock()

    @property
    def name(self) -> str:
        return f"gateway({self.small.name}|{self.strong.name})"

    def route(self, user: str) -> str:
        question = user.rsplit("Question:", 1)[-1].split("\n\n", 1)[0].lower()
        hard = len(question.split()) > 25 or any(
            word in question for word in ("compare", "why", "explain", "difference")
        )
        return "strong" if hard else "small"

    def cost(self, route: str, reply: Reply) -> float:
        price_in, price_out = self.prices[route]
        tokens_in = reply.input_tokens or 0
        tokens_out = reply.output_tokens or 0
        return round((tokens_in * price_in + tokens_out * price_out) / 1_000_000, 6)

    def _remove_expired(self, now: float) -> None:
        expired = [key for key, (_reply, expires_at) in self.cache.items() if expires_at <= now]
        for key in expired:
            del self.cache[key]

    def complete(self, system: str, user: str, temperature: float = 0.0, max_tokens: int = 600) -> Reply:
        route = self.route(user)
        model = self.strong if route == "strong" else self.small
        key = hashlib.sha256(f"{model.name}\n{system}\n{user}".encode("utf-8")).hexdigest()

        with self._lock:
            now = time.monotonic()
            self._remove_expired(now)
            cached = self.cache.get(key)
            if cached is not None:
                self.cache.move_to_end(key)
                self.calls.append(
                    {
                        "route": route,
                        "model": model.name,
                        "cached": True,
                        "cost": 0.0,
                        "latency_ms": 0,
                        "tokens": 0,
                    }
                )
                return cached[0]
            if self.spent >= self.budget:
                raise BudgetExceeded(f"daily LLM budget of {self.budget} reached")

        start = time.perf_counter()
        reply = model.complete(system, user, temperature, max_tokens)
        latency_ms = round((time.perf_counter() - start) * 1000)
        call_cost = self.cost(route, reply)
        tokens = (reply.input_tokens or 0) + (reply.output_tokens or 0)

        with self._lock:
            self.spent += call_cost
            if self.cache_max_entries and self.cache_ttl_seconds:
                now = time.monotonic()
                self._remove_expired(now)
                self.cache[key] = (reply, now + self.cache_ttl_seconds)
                self.cache.move_to_end(key)
                while len(self.cache) > self.cache_max_entries:
                    self.cache.popitem(last=False)
            self.calls.append(
                {
                    "route": route,
                    "model": model.name,
                    "cached": False,
                    "cost": call_cost,
                    "latency_ms": latency_ms,
                    "tokens": tokens,
                }
            )
        return reply


def from_env() -> Gateway:
    """Build a Gateway from environment variables (defaults to offline stand-in)."""
    from recon_ml.llm import client

    _load_dotenv()
    provider = os.environ.get("LLM_PROVIDER", "offline").strip().lower()
    if provider == "offline":
        from recon_ml.llm.agent import OfflineAgentLLM

        small = OfflineAgentLLM()
        strong = OfflineAgentLLM()
        strong.name = "offline-agent-strong"
        return Gateway(small, strong)

    small = client.get_llm()
    strong_model = os.environ.get("LLM_STRONG_MODEL", "").strip()
    if not strong_model:
        return Gateway(small)
    if provider == "anthropic":
        strong = client.AnthropicLLM(strong_model)
    else:
        strong = client.OpenAICompatibleLLM(strong_model, os.environ.get("LLM_BASE_URL"))
    return Gateway(small, strong)
