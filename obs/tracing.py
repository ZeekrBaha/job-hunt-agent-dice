"""Langfuse + Arize Phoenix instrumentation. Both are no-ops if unconfigured."""
from __future__ import annotations

import functools
from typing import Any, Callable

from config import settings

try:
    from langfuse.decorators import observe as _langfuse_observe

    _LANGFUSE_OK = bool(settings.langfuse_public_key and settings.langfuse_secret_key)
except Exception:
    _LANGFUSE_OK = False


def observe(name: str | None = None) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Wrap a function with Langfuse tracing when configured."""

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        if _LANGFUSE_OK:
            return _langfuse_observe(name=name or fn.__name__)(fn)

        @functools.wraps(fn)
        def passthrough(*args: Any, **kwargs: Any) -> Any:
            return fn(*args, **kwargs)

        return passthrough

    return decorator


def init_phoenix() -> None:
    """Start/attach to Phoenix for OpenInference LLM traces."""
    try:
        from phoenix.otel import register

        register(
            project_name="job-hunt-agent",
            endpoint=settings.phoenix_collector_endpoint,
            auto_instrument=True,
        )
    except Exception:
        pass
