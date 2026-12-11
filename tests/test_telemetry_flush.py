"""Buffered spans are exported when the app stops, not left to atexit.

uvicorn restores the default SIGTERM handler after a graceful shutdown and raises the
signal again (uvicorn/server.py, ``capture_signals``), so the process dies by the
signal and atexit never runs: the SDK's own exit hook cannot flush. Measured
2026-12-04: one request, SIGTERM within the batch processor's 5 s delay, 0 traces in
Jaeger. The lifespan is the last code that runs; py-common's ``build_lifespan`` flushes
there since 0.5.0.
"""

from __future__ import annotations

import py_common.telemetry
import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from py_common.runtime import LifespanResource

import src.main
from src.config import Settings


async def test_the_lifespan_flushes_spans_after_every_other_resource_stopped(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    # A delay no test waits out: only an explicit flush can export these spans.
    provider.add_span_processor(BatchSpanProcessor(exporter, schedule_delay_millis=600_000))
    monkeypatch.setattr(py_common.telemetry, "_provider", provider)
    tracer = provider.get_tracer("test")

    async def _noop() -> None:
        return None

    async def _db_shutdown() -> None:
        tracer.start_span("database.dispose").end()  # work done while stopping

    # The real resource connects to Postgres on startup.
    monkeypatch.setattr(
        src.main,
        "database_lifespan_resource",
        lambda _engine: LifespanResource(name="database", startup=_noop, shutdown=_db_shutdown),
    )
    app = src.main.create_app(settings)

    async with app.router.lifespan_context(app):
        tracer.start_span("request").end()
        assert exporter.get_finished_spans() == ()  # still buffered

    assert [s.name for s in exporter.get_finished_spans()] == ["request", "database.dispose"]
