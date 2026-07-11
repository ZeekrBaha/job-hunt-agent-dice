"""Swappable LLM provider (Claude | OpenAI). All calls wrapped by Langfuse."""
from __future__ import annotations

from typing import Literal

from anthropic import Anthropic
from openai import OpenAI

from config import settings
from obs.tracing import observe

Provider = Literal["claude", "openai"]

CLAUDE_MODEL = "claude-opus-4-7"


class LLM:
    def __init__(self, provider: Provider | None = None) -> None:
        self.provider: Provider = provider or settings.llm_provider  # type: ignore
        if self.provider == "claude":
            self._claude = Anthropic(api_key=settings.anthropic_api_key.get_secret_value())
        elif self.provider == "openai":
            self._openai = OpenAI(api_key=settings.openai_api_key.get_secret_value())
        else:
            raise ValueError(f"Unknown provider: {self.provider}")

    @observe(name="llm.complete")
    def complete(self, system: str, user: str, max_tokens: int = 1024) -> str:
        if self.provider == "claude":
            resp = self._claude.messages.create(
                model=CLAUDE_MODEL,
                max_tokens=max_tokens,
                system=system,
                messages=[{"role": "user", "content": user}],
            )
            return resp.content[0].text  # type: ignore[union-attr]

        resp = self._openai.chat.completions.create(
            model=settings.openai_model,
            max_tokens=max_tokens,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        )
        return resp.choices[0].message.content or ""


llm = LLM()
