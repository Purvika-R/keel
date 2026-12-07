from pathlib import Path
import sys

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core import llm_factory


def test_llm_transient_error_retries_and_records_attempt(monkeypatch):
    calls = []
    retry_events = []
    monkeypatch.setattr(llm_factory.time, "sleep", lambda _delay: None)

    def invoke():
        calls.append(1)
        if len(calls) == 1:
            raise httpx.ConnectError("temporary provider outage")
        return "real provider result"

    result = llm_factory.invoke_with_transient_retries(
        invoke,
        operation="test extraction",
        on_retry=lambda attempt, exc: retry_events.append((attempt, type(exc).__name__)),
    )
    assert result == "real provider result"
    assert len(calls) == 2
    assert retry_events == [(1, "ConnectError")]


def test_llm_permanent_error_is_not_retried(monkeypatch):
    calls = []
    monkeypatch.setattr(llm_factory.time, "sleep", lambda _delay: None)

    def invoke():
        calls.append(1)
        raise ValueError("invalid structured output")

    with pytest.raises(ValueError, match="invalid structured output"):
        llm_factory.invoke_with_transient_retries(invoke, operation="test extraction")
    assert len(calls) == 1
