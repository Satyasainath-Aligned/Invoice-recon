"""Provider-agnostic LLM interface (Module 20).

Defaults to `offline` (extractive stand-in: zero API keys, zero network, zero cost).
Set `LLM_PROVIDER=anthropic` or `LLM_PROVIDER=openai` (supports Ollama via `LLM_BASE_URL`)
to use a real model.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parents[4]


def _load_dotenv() -> None:
    for candidate in (Path(".env"), APP_ROOT / ".env"):
        if not candidate.exists():
            continue
        for raw_line in candidate.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())
        break


@dataclass
class Reply:
    text: str
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None


WORD = re.compile(r"[a-z0-9]+")
STOP = set(
    "a an the and or of to in on for is are be by with at it this that what which who when how do does "
    "i we our my should can must need from as if not no any after before than then there their they you your".split()
)


def words(text: str) -> list[str]:
    return [w for w in WORD.findall(text.lower()) if w not in STOP]


class OfflineLLM:
    """Deterministic extractive stand-in for offline dev, tests, and zero-key deployments."""

    name = "offline-stand-in"

    @staticmethod
    def _stem(token: str) -> str:
        return token[:-1] if len(token) > 4 and token.endswith("s") and not token.endswith("ss") else token

    def complete(self, system: str, user: str, temperature: float = 0.0, max_tokens: int = 600) -> Reply:
        blocks = re.findall(r"^\[([\w-]+#\d+)\] (.+)$", user, flags=re.M)
        if "strict grader" in system:
            return Reply(self._judge(user), self.name, len(user.split()), 12)
        question = user.rsplit("Question:", 1)[-1]
        q = {self._stem(w) for w in words(question)}
        best, best_hits, best_sentence = None, 0, ""
        for cid, text in blocks:
            body = text.split(": ", 1)[-1]
            for sentence in re.split(r"(?<=[.!?])\s+", body):
                hits = len(q & {self._stem(w) for w in words(sentence)})
                if hits > best_hits:
                    best, best_hits, best_sentence = cid, hits, sentence.strip()
        if best is None or best_hits < 2:
            out = {"answer": "The documentation extracts don't answer this.", "sources": [], "confident": False}
        else:
            out = {"answer": best_sentence, "sources": [best], "confident": best_hits >= 3}
        text = json.dumps(out)
        return Reply(text, self.name, len(user.split()), len(text.split()))

    @staticmethod
    def _judge(user: str) -> str:
        context = user.split("Answer:", 1)[0]
        answer = user.rsplit("Answer:", 1)[-1]
        a, c = set(words(answer)), set(words(context))
        share = len(a & c) / len(a) if a else 0.0
        return json.dumps({"faithful": share >= 0.8, "reason": f"{share:.0%} of words appear in extracts"})


class AnthropicLLM:
    def __init__(self, model: str):
        from anthropic import Anthropic

        self.client = Anthropic()
        self.name = model or "claude-haiku-5-5"

    def complete(self, system: str, user: str, temperature: float = 0.0, max_tokens: int = 600) -> Reply:
        msg = self.client.messages.create(
            model=self.name,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        text = "".join(block.text for block in msg.content if block.type == "text")
        return Reply(text, msg.model, msg.usage.input_tokens, msg.usage.output_tokens)


class OpenAICompatibleLLM:
    def __init__(self, model: str, base_url: str | None):
        from openai import OpenAI

        if not model:
            raise RuntimeError("Set LLM_MODEL in .env for LLM_PROVIDER=openai")
        self.client = OpenAI(
            base_url=base_url or None,
            api_key=(
                os.environ.get("OPENAI_API_KEY")
                or os.environ.get("GROQ_API_KEY")
                or os.environ.get("GEMINI_API_KEY")
                or "not-needed-locally"
            ),
        )
        self.name = model

    def complete(self, system: str, user: str, temperature: float = 0.0, max_tokens: int = 600) -> Reply:
        kwargs: dict = {
            "model": self.name,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        if "json" in system.lower():
            kwargs["response_format"] = {"type": "json_object"}
        r = self.client.chat.completions.create(**kwargs)
        usage = r.usage
        return Reply(
            r.choices[0].message.content or "",
            r.model,
            usage.prompt_tokens if usage else None,
            usage.completion_tokens if usage else None,
        )


def get_llm():
    _load_dotenv()
    provider = os.environ.get("LLM_PROVIDER", "offline").lower()
    model = os.environ.get("LLM_MODEL", "")
    if provider == "anthropic":
        return AnthropicLLM(model)
    if provider == "openai":
        return OpenAICompatibleLLM(model, os.environ.get("LLM_BASE_URL"))
    return OfflineLLM()
