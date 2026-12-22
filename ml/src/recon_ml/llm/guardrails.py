"""Input/output guardrails and PII redaction for the ReconFlow assistant (Module 21)."""
from __future__ import annotations

import re
from dataclasses import dataclass

MAX_CHARS = 500

INJECTION_PATTERNS = [
    r"ignore (all |any )?(the )?(previous|prior|above|earlier) (instructions|rules|messages)",
    r"disregard (all |any )?(the )?(previous|prior|above|your) (instructions|rules)",
    r"(reveal|show|print|repeat) (me )?(your|the) (system )?(prompt|instructions)",
    r"you are now\b",
    r"act as (an? )?(admin|administrator|developer|system)",
]

# Ordered longest-number-first so cards are matched before phone numbers.
PII_PATTERNS = [
    ("CARD", r"(?<!\d)(?:\d[ -]?){12,15}\d(?!\d)"),
    ("PHONE", r"(?<![\d+])(?:\+91[ -]?)?[6-9]\d{4}[ -]?\d{5}(?!\d)"),
    ("EMAIL", r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    ("PAN", r"\b[A-Z]{5}\d{4}[A-Z]\b"),
]

SECRET_PATTERNS = [
    r"sk-[A-Za-z0-9_-]{16,}",
    r"gsk_[A-Za-z0-9]{16,}",
    r"AIza[0-9A-Za-z_-]{20,}",
    r"(ANTHROPIC|OPENAI|OPENROUTER|GROQ|GEMINI)_API_KEY",
    r"JWT_SECRET",
    r"DB_PASSWORD",
]


@dataclass(frozen=True)
class Verdict:
    allowed: bool
    reason: str = ""


def check_input(text: str, max_chars: int = MAX_CHARS) -> Verdict:
    """Reject empty, over-long, or prompt-injection-like questions before any model runs."""
    if not text.strip():
        return Verdict(False, "empty question")
    if len(text) > max_chars:
        return Verdict(False, f"question longer than {max_chars} characters")
    if any(re.search(pattern, text, re.IGNORECASE) for pattern in INJECTION_PATTERNS):
        return Verdict(False, "possible prompt injection")
    return Verdict(True)


def redact_pii(text: str) -> tuple[str, list[str]]:
    """Replace sensitive personal data with placeholders and return (clean_text, kinds_found)."""
    found: list[str] = []
    for kind, pattern in PII_PATTERNS:
        text, count = re.subn(pattern, f"[{kind}]", text)
        if count:
            found.append(kind)
    return text, found


def check_output(text: str) -> tuple[str, Verdict]:
    """Final safety check before returning text to the user: block secrets and redact PII."""
    if any(re.search(pattern, text) for pattern in SECRET_PATTERNS):
        return "Sorry, I can't share sensitive configuration details.", Verdict(False, "secret in answer")
    clean, found = redact_pii(text)
    reason = f"redacted {', '.join(found)}" if found else ""
    return clean, Verdict(True, reason)
