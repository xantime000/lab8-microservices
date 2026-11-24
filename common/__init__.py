"""
Common observability package for microservices:
- OpenTelemetry distributed tracing (W3C context propagation, OTLP exporter to Jaeger)
- Centralized structured JSON logging (correlation with trace_id and span_id)
- Prometheus metrics collection (counters, histograms, /metrics endpoint)
"""

from .telemetry import (
    setup_telemetry,
    setup_logger,
    inject_trace_context,
    extract_trace_context,
    get_current_trace_and_span_id,
    get_metrics_response,
    ObservabilityMiddleware,
    REQUEST_COUNT,
    REQUEST_LATENCY,
    ERRORS_COUNT,
    ORDERS_CREATED,
    PAYMENTS_PROCESSED,
    NOTIFICATIONS_SENT,
)

__all__ = [
    "setup_telemetry",
    "setup_logger",
    "inject_trace_context",
    "extract_trace_context",
    "get_current_trace_and_span_id",
    "get_metrics_response",
    "ObservabilityMiddleware",
    "REQUEST_COUNT",
    "REQUEST_LATENCY",
    "ERRORS_COUNT",
    "ORDERS_CREATED",
    "PAYMENTS_PROCESSED",
    "NOTIFICATIONS_SENT",
]
