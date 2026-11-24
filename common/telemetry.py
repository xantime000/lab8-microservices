import json
import logging
import os
import sys
import time
from datetime import datetime, timezone
from typing import Optional, Tuple
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
from opentelemetry.trace import Status, StatusCode

from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST

# Prometheus Metrics Definitions
REQUEST_COUNT = Counter(
    "http_requests_total",
    "Total incoming HTTP requests count",
    ["method", "endpoint", "status", "service"]
)

REQUEST_LATENCY = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["endpoint", "service"],
    buckets=[0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0]
)

ERRORS_COUNT = Counter(
    "errors_total",
    "Total application errors count",
    ["service", "error_type"]
)

ORDERS_CREATED = Counter(
    "orders_created_total",
    "Total business orders created count",
    ["status"]
)

PAYMENTS_PROCESSED = Counter(
    "payments_processed_total",
    "Total business payments processed count",
    ["status"]
)

NOTIFICATIONS_SENT = Counter(
    "notifications_sent_total",
    "Total business notifications dispatched count",
    ["channel"]
)


def get_current_trace_and_span_id() -> Tuple[Optional[str], Optional[str]]:
    """Return formatted 32-hex trace_id and 16-hex span_id if an active span exists."""
    span = trace.get_current_span()
    if span is not None:
        ctx = span.get_span_context()
        if ctx is not None and ctx.trace_id != 0:
            return f"{ctx.trace_id:032x}", f"{ctx.span_id:016x}"
    return None, None


class StructuredJSONFormatter(logging.Formatter):
    """
    Format log records as JSON with trace_id correlation.
    Fields match required checklist specifications: service_name, level, trace_id, span_id, message.
    """
    def __init__(self, service_name: str):
        super().__init__()
        self.service_name = service_name

    def format(self, record: logging.LogRecord) -> str:
        trace_id, span_id = get_current_trace_and_span_id()
        
        # Override service_name if passed explicitly in extra
        svc = getattr(record, "service_name", self.service_name)
        dt_str = datetime.fromtimestamp(record.created, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
        
        log_entry = {
            "timestamp": dt_str,
            "service_name": svc,
            "level": record.levelname,
            "trace_id": trace_id,
            "span_id": span_id,
            "message": record.getMessage(),
        }

        # Include any extra custom metadata if present
        if hasattr(record, "custom_data") and isinstance(record.custom_data, dict):
            log_entry["data"] = record.custom_data

        if record.exc_info:
            log_entry["exception"] = self.formatException(record.exc_info)

        return json.dumps(log_entry, ensure_ascii=False)


class FlushingFileHandler(logging.FileHandler):
    """FileHandler that flushes immediately after every emit."""
    def emit(self, record):
        super().emit(record)
        self.flush()


def setup_logger(service_name: str) -> logging.Logger:
    """Configures structured JSON logger for console stdout and file output."""
    logger = logging.getLogger(service_name)
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    formatter = StructuredJSONFormatter(service_name=service_name)

    # 1. Console Stream Handler (stdout)
    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)

    # 2. File Handler (for Promtail / Loki ingestion)
    default_log_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "logs")
    log_dir = os.getenv("LOG_DIR") or default_log_dir
    if not os.path.isabs(log_dir):
        log_dir = os.path.abspath(log_dir)
        
    try:
        os.makedirs(log_dir, exist_ok=True)
        file_path = os.path.join(log_dir, f"{service_name}.log")
        file_handler = FlushingFileHandler(file_path, encoding="utf-8")
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
    except Exception as exc:
        logger.warning(f"Could not initialize file logging in {log_dir}: {exc}")

    # Prevent root logger propagation duplicates
    logger.propagate = False
    return logger


def setup_telemetry(service_name: str, otlp_endpoint: Optional[str] = None):
    """
    Initialize OpenTelemetry SDK with OTLP HTTP trace exporter to Jaeger.
    Configures resource attributes and sets global tracer provider.
    """
    endpoint = (
        otlp_endpoint
        or os.getenv("JAEGER_OTLP_ENDPOINT")
        or os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
        or "http://jaeger:4318/v1/traces"
    )

    resource = Resource.create({
        "service.name": service_name,
        "service.version": "1.0.0",
        "deployment.environment": os.getenv("ENV", "production")
    })

    provider = TracerProvider(resource=resource)

    try:
        exporter = OTLPSpanExporter(endpoint=endpoint)
        processor = BatchSpanProcessor(exporter)
        provider.add_span_processor(processor)
    except Exception as exc:
        print(f"Warning: Failed to initialize OTLP exporter to {endpoint}: {exc}")

    trace.set_tracer_provider(provider)
    return trace.get_tracer(service_name)


def inject_trace_context(headers: dict) -> dict:
    """Inject W3C traceparent context into outgoing HTTP request headers."""
    TraceContextTextMapPropagator().inject(carrier=headers)
    return headers


def extract_trace_context(headers: dict):
    """Extract W3C traceparent context from incoming HTTP request headers."""
    # Convert header keys to lowercase for standard extraction
    normalized_headers = {k.lower(): v for k, v in headers.items()}
    return TraceContextTextMapPropagator().extract(carrier=normalized_headers)


class ObservabilityMiddleware(BaseHTTPMiddleware):
    """
    FastAPI middleware for:
    1. Tracing incoming HTTP requests (extracting parent context & creating span)
    2. Logging HTTP request lifecycle in JSON format
    3. Recording Prometheus metrics (requests count, duration histogram, errors)
    4. Injecting X-Trace-ID in response headers for client correlation
    """
    def __init__(self, app: ASGIApp, service_name: str, logger: logging.Logger):
        super().__init__(app)
        self.service_name = service_name
        self.logger = logger
        self.tracer = trace.get_tracer(service_name)

    async def dispatch(self, request: Request, call_next):
        # Exclude /metrics from heavy tracing to prevent noise
        is_metrics_path = request.url.path == "/metrics"
        
        extracted_ctx = extract_trace_context(dict(request.headers))
        span_name = f"HTTP {request.method} {request.url.path}"
        
        start_time = time.perf_counter()
        endpoint = request.url.path
        method = request.method

        with self.tracer.start_as_current_span(span_name, context=extracted_ctx) as span:
            span.set_attribute("http.method", method)
            span.set_attribute("http.url", str(request.url))
            span.set_attribute("service.name", self.service_name)

            trace_id, _ = get_current_trace_and_span_id()

            if not is_metrics_path:
                self.logger.info(
                    f"Incoming request: {method} {endpoint}",
                    extra={"custom_data": {"client": request.client.host if request.client else "unknown"}}
                )

            try:
                response: Response = await call_next(request)
                status_code = response.status_code
            except Exception as exc:
                duration = time.perf_counter() - start_time
                status_code = 500
                span.set_status(Status(StatusCode.ERROR, str(exc)))
                span.record_exception(exc)
                
                ERRORS_COUNT.labels(service=self.service_name, error_type=type(exc).__name__).inc()
                REQUEST_COUNT.labels(method=method, endpoint=endpoint, status="500", service=self.service_name).inc()
                REQUEST_LATENCY.labels(endpoint=endpoint, service=self.service_name).observe(duration)
                
                self.logger.error(
                    f"Unhandled exception during {method} {endpoint}: {exc}",
                    exc_info=True
                )
                raise exc

            duration = time.perf_counter() - start_time
            span.set_attribute("http.status_code", status_code)

            if status_code >= 400:
                span.set_status(Status(StatusCode.ERROR, f"HTTP Error {status_code}"))
                if status_code >= 500:
                    ERRORS_COUNT.labels(service=self.service_name, error_type=f"HTTP_{status_code}").inc()

            REQUEST_COUNT.labels(method=method, endpoint=endpoint, status=str(status_code), service=self.service_name).inc()
            REQUEST_LATENCY.labels(endpoint=endpoint, service=self.service_name).observe(duration)

            if not is_metrics_path:
                level = logging.ERROR if status_code >= 500 else (logging.WARNING if status_code >= 400 else logging.INFO)
                self.logger.log(
                    level,
                    f"Finished {method} {endpoint} -> Status: {status_code} (took {duration:.4f}s)",
                    extra={"custom_data": {"status_code": status_code, "duration_sec": round(duration, 4)}}
                )

            if trace_id:
                response.headers["X-Trace-ID"] = trace_id

            return response


def get_metrics_response() -> Response:
    """Return raw Prometheus metrics string with correct OpenMetrics content-type."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
