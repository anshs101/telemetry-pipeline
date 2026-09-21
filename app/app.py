"""
A tiny fake e-commerce app: /browse -> /checkout -> /payment.

  1. Latency is randomized (some requests are fast, some are slow).
  2. Each endpoint has a baked-in failure rate, so "count errors per
     minute" actually produces a non-trivial, changing number over time.

Every request does two things with its outcome:
  (a) Gets wrapped in a real OpenTelemetry trace/span.
  (b) Gets flattened into a single JSON record and published to a Kafka
      topic, which Apache Pinot ingests in real time for analysis.
"""

import json
import os
import random
import time
import uuid

from flask import Flask, jsonify
from kafka import KafkaProducer
from opentelemetry import trace

from telemetry import setup_telemetry

app = Flask(__name__)
tracer = setup_telemetry(app)

KAFKA_BOOTSTRAP = os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "localhost:29092")
TOPIC = "telemetry-events"

# Retry connecting to Kafka a few times -- on `docker compose up`, this app
# container often starts faster than Kafka finishes initializing.
producer = None
for attempt in range(10):
    try:
        producer = KafkaProducer(
            bootstrap_servers=KAFKA_BOOTSTRAP,
            value_serializer=lambda v: json.dumps(v).encode("utf-8"),
        )
        break
    except Exception as e:
        print(f"Kafka not ready yet (attempt {attempt + 1}/10): {e}")
        time.sleep(5)

if producer is None:
    raise RuntimeError("Could not connect to Kafka after 10 attempts")


# Each endpoint gets its own baseline latency and failure rate, so the
# data has some real structure to discover later (e.g. "payment is
# slower and flakier than browse", which is realistic).
ENDPOINT_PROFILES = {
    "browse": {"base_latency_ms": 40, "jitter_ms": 30, "error_rate": 0.02},
    "checkout": {"base_latency_ms": 90, "jitter_ms": 60, "error_rate": 0.06},
    "payment": {"base_latency_ms": 150, "jitter_ms": 120, "error_rate": 0.10},
}

ERROR_TYPES = ["TIMEOUT", "UPSTREAM_5XX", "VALIDATION_FAILED", "RATE_LIMITED"]


def publish_event(endpoint, method, status, latency_ms, error_type, trace_id):
    """Flatten one request's outcome into a JSON record and send to Kafka.

    This is the schema Pinot will ingest. Having no nested objects makes the Pinot table config and SQL
    queries much simpler.
    """
    event = {
        "service_name": "checkout-demo-app",
        "endpoint": endpoint,
        "method": method,
        "status": status,               # "SUCCESS" or "ERROR"
        "error_type": error_type or "NONE",
        "latency_ms": latency_ms,
        "trace_id": trace_id,
        "event_ts": int(time.time() * 1000),  # epoch millis, required by Pinot's dateTime column
    }
    producer.send(TOPIC, value=event)


def simulate_request(endpoint_name):
    """Shared logic for all three endpoints: sleep to fake latency, roll
    the dice for failure, emit telemetry, return a response."""
    profile = ENDPOINT_PROFILES[endpoint_name]

    with tracer.start_as_current_span(endpoint_name) as span:
        latency_ms = profile["base_latency_ms"] + random.uniform(0, profile["jitter_ms"])
        time.sleep(latency_ms / 1000.0)

        failed = random.random() < profile["error_rate"]
        status = "ERROR" if failed else "SUCCESS"
        error_type = random.choice(ERROR_TYPES) if failed else None

        span.set_attribute("http.route", f"/{endpoint_name}")
        span.set_attribute("outcome", status)
        if error_type:
            span.set_attribute("error.type", error_type)

        trace_id = format(span.get_span_context().trace_id, "032x")

        publish_event(
            endpoint=endpoint_name,
            method="POST",
            status=status,
            latency_ms=round(latency_ms, 2),
            error_type=error_type,
            trace_id=trace_id,
        )

        response = {
            "endpoint": endpoint_name,
            "status": status,
            "latency_ms": round(latency_ms, 2),
            "trace_id": trace_id,
        }
        if failed:
            response["error_type"] = error_type
            return jsonify(response), 500
        return jsonify(response), 200


@app.route("/browse", methods=["POST"])
def browse():
    return simulate_request("browse")


@app.route("/checkout", methods=["POST"])
def checkout():
    return simulate_request("checkout")


@app.route("/payment", methods=["POST"])
def payment():
    return simulate_request("payment")


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
