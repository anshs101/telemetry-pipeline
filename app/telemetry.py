"""

This is the "industry standard" half of the assignment: it uses the actual
OpenTelemetry SDK. Every incoming Flask request automatically
gets wrapped in a "span" (a timed record of one unit of work), and those
spans are exported over OpenTelemetry Protocol to the Collector,
which then forwards them to Jaeger so you can visually inspect request
traces in a browser.
"""

import os

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.flask import FlaskInstrumentor

OTLP_ENDPOINT = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4318")


def setup_telemetry(app, service_name="checkout-demo-app"):
    """Wire up OpenTelemetry tracing for a Flask app instance."""

    # A "Resource" is metadata attached to every span -- here, just the
    # service name, so Jaeger can group traces by which service produced them.
    resource = Resource.create({"service.name": service_name})

    provider = TracerProvider(resource=resource)

    # BatchSpanProcessor buffers spans and sends them in batches rather than
    # one HTTP request per span
    exporter = OTLPSpanExporter(endpoint=f"{OTLP_ENDPOINT}/v1/traces")
    provider.add_span_processor(BatchSpanProcessor(exporter))

    trace.set_tracer_provider(provider)

    # This automatically wraps every Flask route in a span
    FlaskInstrumentor().instrument_app(app)

    return trace.get_tracer(service_name)
