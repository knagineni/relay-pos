"""Opt-in OTLP spans. Only opaque IDs and step names cross process boundaries."""

import os
from contextlib import nullcontext
from functools import lru_cache


def enabled():
    return bool(os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"))


@lru_cache
def tracer():
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider(
        resource=Resource.create({"service.name": os.getenv("OTEL_SERVICE_NAME", "relay")})
    )
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    return provider.get_tracer("relay")


def carrier():
    headers = {}
    if enabled():
        from opentelemetry.trace.propagation.tracecontext import (
            TraceContextTextMapPropagator,
        )

        TraceContextTextMapPropagator().inject(headers)
    return headers


def span(name, parent=None, **attrs):
    if not enabled():
        return nullcontext()
    context = None
    if parent:
        from opentelemetry.trace.propagation.tracecontext import (
            TraceContextTextMapPropagator,
        )

        context = TraceContextTextMapPropagator().extract(parent)
    return tracer().start_as_current_span(
        name,
        context=context,
        attributes=attrs,
        record_exception=False,
        set_status_on_exception=False,
    )
