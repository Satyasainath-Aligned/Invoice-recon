"""Production observability for ReconFlow API (Module 28): JSON logs, RED metrics, and traces."""
from __future__ import annotations

import json
import logging
import os
import sys
import time
import uuid
from contextvars import ContextVar
from datetime import datetime, timezone

from fastapi import FastAPI, Request, Response
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import ConsoleSpanExporter, SimpleSpanProcessor
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Histogram, generate_latest

DEFAULT_SERVICE = "invoice-reconciliation-api"
request_id_var: ContextVar[str] = ContextVar("request_id", default="-")
log = logging.getLogger("app.http")
BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)


def service_name() -> str:
    return os.environ.get("OTEL_SERVICE_NAME", DEFAULT_SERVICE).strip() or DEFAULT_SERVICE


def current_trace_id() -> str:
    """Active OpenTelemetry trace ID as 32 hex chars, or '-' when no valid span is active."""
    ctx = trace.get_current_span().get_span_context()
    return format(ctx.trace_id, "032x") if ctx.is_valid else "-"


class JsonFormatter(logging.Formatter):
    """Format every log record as one UTC ISO-8601 JSON line."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "service": service_name(),
            "request_id": request_id_var.get(),
            "trace_id": current_trace_id(),
            **getattr(record, "fields", {}),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def setup_logging(level: str | None = None) -> None:
    """Configure structured JSON logging on stdout for the process."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel((level or os.environ.get("LOG_LEVEL", "INFO")).upper())
    logging.getLogger("uvicorn.access").disabled = True


def setup_tracing() -> TracerProvider:
    """Configure OpenTelemetry TracerProvider once per process."""
    current = trace.get_tracer_provider()
    if isinstance(current, TracerProvider):
        return current
    provider = TracerProvider(resource=Resource.create({"service.name": service_name()}))
    if os.environ.get("OTEL_TRACES_CONSOLE") == "1":
        provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))
    trace.set_tracer_provider(provider)
    return provider


def route_label(request: Request) -> str:
    """Return the route template (never raw IDs) or 'unmatched' to avoid high-cardinality metrics."""
    route = request.scope.get("route")
    if route is None:
        return "unmatched"
    path = getattr(route, "path_format", None) or getattr(route, "path", None) or ""
    if not path:
        return "unmatched"
    prefix = request.scope.get("root_path", "")
    return f"{prefix}{path}" if prefix and not path.startswith(prefix) else path


def instrument(app: FastAPI, tracer_provider: TracerProvider | None = None) -> FastAPI:
    """Attach X-Request-ID propagation, JSON logs, RED metrics (/metrics), and trace spans."""
    setup_logging()
    provider = tracer_provider or setup_tracing()
    tracer = provider.get_tracer("app.http")
    registry = CollectorRegistry()
    requests_total = Counter(
        "http_requests_total",
        "HTTP requests by method, route template, and status",
        ["method", "route", "status"],
        registry=registry,
    )
    duration = Histogram(
        "http_request_duration_seconds",
        "HTTP request duration in seconds by method and route template",
        ["method", "route"],
        buckets=BUCKETS,
        registry=registry,
    )
    app.state.metrics_registry = registry

    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)

    @app.middleware("http")
    async def observe(request: Request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
        token = request_id_var.set(rid)
        start = time.perf_counter()
        status = 500
        response = None
        with tracer.start_as_current_span(f"{request.method} {request.url.path}", kind=trace.SpanKind.SERVER) as span:
            try:
                response = await call_next(request)
                status = response.status_code
            except Exception:
                log.exception(
                    "unhandled error",
                    extra={"fields": {"method": request.method, "path": request.url.path}},
                )
                raise
            finally:
                seconds = time.perf_counter() - start
                route = route_label(request)
                span.update_name(f"{request.method} {route}")
                span.set_attribute("http.request.method", request.method)
                span.set_attribute("http.route", route)
                span.set_attribute("http.response.status_code", status)
                if route != "/metrics":
                    requests_total.labels(request.method, route, str(status)).inc()
                    duration.labels(request.method, route).observe(seconds)
                    level = logging.ERROR if status >= 500 else logging.WARNING if status >= 400 else logging.INFO
                    log.log(
                        level,
                        "request",
                        extra={
                            "fields": {
                                "method": request.method,
                                "route": route,
                                "status": status,
                                "duration_ms": round(seconds * 1000, 1),
                            }
                        },
                    )
                request_id_var.reset(token)
        if response is not None:
            response.headers["X-Request-ID"] = rid
        return response

    return app
