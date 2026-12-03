"""FastAPI's built-in OpenTelemetry is on, configured by py-common, and probes stay out.

``OTEL__FASTAPI_NATIVE`` has to reach both ``create_base_app`` and ``setup_telemetry``:
either one alone gives traces that look fine at a glance (the instrumentor's, or
native spans for every probe), so the test checks what each half adds.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

import httpx
import opentelemetry.trace
import py_common.telemetry
import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from src.config import Settings, get_settings
from tests.fakes import make_user


@pytest.fixture
def exporter(monkeypatch: pytest.MonkeyPatch) -> Iterator[InMemorySpanExporter]:
    # The global provider can be set once per process, so stand one in for it rather
    # than letting setup_tracing build the OTLP one (and instrument every client).
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(py_common.telemetry, "setup_tracing", lambda **_: provider)
    monkeypatch.setattr(opentelemetry.trace, "get_tracer_provider", lambda: provider)
    yield exporter
    provider.shutdown()


@pytest.fixture
def settings(exporter: InMemorySpanExporter) -> Settings:
    base = get_settings()
    otel = base.otel.model_copy(
        update={"enabled": True, "fastapi_native": True, "metrics_enabled": False}
    )
    return base.model_copy(update={"otel": otel})


async def test_requests_get_operation_spans_and_probes_none(
    client: httpx.AsyncClient,
    exporter: InMemorySpanExporter,
    save: Any,
    login_as: Callable[[str], None],
) -> None:
    await save(make_user(oidc_provider_id="kc-an"))
    login_as("kc-an")

    assert (await client.get("/v1/users/me")).status_code == 200
    assert (await client.get("/health/live")).status_code == 200

    spans = exporter.get_finished_spans()
    (root,) = [s for s in spans if s.name == "GET /v1/users/me"]
    children = {s.name for s in spans if s.parent and s.parent.span_id == root.context.span_id}
    assert {"fastapi.dependencies", "fastapi.endpoint"} <= children  # native, not the instrumentor
    assert not [s.name for s in spans if "health" in s.name]
