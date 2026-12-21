"""Retrieve -> prompt -> validated JSON answer with citation filtering and fallback (Module 20)."""
from __future__ import annotations

import re

from pydantic import BaseModel, ValidationError

from recon_ml.llm.chunking import Chunk
from recon_ml.llm.client import Reply


class Answer(BaseModel):
    answer: str
    sources: list[str]
    confident: bool


SYSTEM = (
    "You answer questions from the team using ONLY the documentation extracts you are given.\n"
    "Rules: quote numbers and names exactly as written; never use outside knowledge; if the extracts don't "
    "answer the question, say so and set confident to false.\n"
    'Reply with JSON only, no other text: {"answer": "...", "sources": ["<extract id>", ...], "confident": true}'
)
FALLBACK = Answer(
    answer="Sorry, I couldn't answer that. Please check the project docs or ask your lead.",
    sources=[],
    confident=False,
)


def build_prompt(question: str, chunks: list[Chunk]) -> str:
    lines = ["Documentation extracts:"] + [f"[{c.id}] {c.text}" for c in chunks] + ["", f"Question: {question}"]
    return "\n".join(lines)


def parse_answer(text: str, allowed: set[str]) -> Answer:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    answer = Answer.model_validate_json(cleaned)
    answer.sources = [s for s in answer.sources if s in allowed]
    return answer


def ask(question: str, retriever, llm, k: int = 3) -> tuple[Answer, Reply | None, list[Chunk]]:
    chunks = retriever.search(question, k=k)
    if not chunks:
        return FALLBACK, None, []
    allowed = {c.id for c in chunks}
    prompt = build_prompt(question, chunks)

    reply = llm.complete(SYSTEM, prompt)
    try:
        return parse_answer(reply.text, allowed), reply, chunks
    except ValidationError:
        retry_prompt = prompt + "\n\nYour last reply was not valid JSON. Reply with JSON only."
        reply = llm.complete(SYSTEM, retry_prompt)
        try:
            return parse_answer(reply.text, allowed), reply, chunks
        except ValidationError:
            return FALLBACK, reply, chunks
