# Telemetry pipeline

A small, real, end-to-end version of what a production observability
platform does: generate telemetry -> collect it -> store it in a real-time
OLAP database -> query and statistically analyze it.

## Architecture

```
Flask app (checkout demo)
   |
   |--(A) OpenTelemetry traces --> OTel Collector --> Jaeger (view traces in browser)
   |
   `--(B) flattened JSON events --> Kafka --> Apache Pinot (real-time OLAP) --> SQL queries + stats
```

Two parallel telemetry paths on purpose:

- **Path A (traces)** uses the real OpenTelemetry SDK -- the actual
  industry-standard instrumentation library. This is for *learning the
  standard itself*: spans, trace context, the collector pattern.
- **Path B (structured events)** is a flattened, analytics-ready JSON
  record of the same request outcome, sent straight to Kafka for Pinot to
  ingest. Raw OpenTelemetry trace data is deeply nested and expensive to
  query in aggregate -- so a real system structures it into something
  queryable *before* handing it to an analysis layer. This split is a
  small-scale echo of what a "Context Engine" does at a larger scale:
  never feed raw, unstructured telemetry directly into analysis.

## Prerequisites

- Docker and Docker Compose installed
- Python 3.9+ installed locally (for the scripts, outside the containers)
- `pip install requests pandas` (for the scripts in `scripts/` and `analysis/`)

## Step-by-step

### 1. Start the infrastructure

```bash
docker compose up -d --build
```

This starts Zookeeper, Kafka, the 3-node Pinot cluster (controller, broker,
server), Jaeger, the OTel Collector, and the Flask app. Give it **about
30-45 seconds** on first run -- Pinot's controller needs time to fully
initialize before it will accept the schema/table registration below.

Check everything is up:
```bash
docker compose ps
```

### 2. Register the Pinot schema and table

```bash
chmod +x scripts/init_pinot.sh
./scripts/init_pinot.sh
```

This tells Pinot: here's what columns to expect (`schema.json`), and here's
where to consume data from in real time (`table-config.json`, pointing at
the `telemetry-events` Kafka topic).

Confirm it worked by opening **http://localhost:9000** (Pinot's own UI) --
you should see a `telemetry_events` table listed.

### 3. Generate traffic

In a separate terminal:
```bash
python scripts/load_test.py
```

Let this run for **at least 10-15 minutes** so you get a meaningful
time series. Leave it running in the background while you explore the
other pieces.

### 4. Watch traces in Jaeger

Open **http://localhost:16686**, select `checkout-demo-app` as the
service, and click "Find Traces." You'll see individual request traces,
including the ones that failed -- click into one to see the span
attributes (`outcome`, `error.type`, etc.) set in `app.py`.

### 5. Query Pinot directly

Either use the SQL console built into the Pinot UI at
**http://localhost:9000** (Query Console tab), or run:

```bash
python scripts/query_errors_per_minute.py
```

This is the literal "count errors per minute" deliverable, as a real SQL
query running against real-time-ingested data.

### 6. Run the statistical analysis

```bash
python analysis/anomaly_detection.py
```

This computes a rolling error-RATE (not just raw count) per minute and
flags any minute that's more than 2 standard deviations away from the
recent rolling average. Since `load_test.py` uses fixed failure
probabilities, you likely won't see dramatic anomalies -- try editing
`ENDPOINT_PROFILES` in `app.py` to temporarily spike the `payment`
endpoint's `error_rate` to `0.5` for a minute or two while the app is
running, then watch the anomaly detector flag it.

### 7. Shut everything down

```bash
docker compose down
```

## What each piece is teaching you

| Piece | What it is | Why it's here |
|---|---|---|
| Flask app | A fake checkout flow with realistic latency/failure | Something that produces telemetry worth analyzing |
| OpenTelemetry SDK | Industry-standard instrumentation | The same standard OccamsHub's platform is built on |
| OTel Collector | A dedicated telemetry-routing service | The "collect logs and traces" step, done the real way |
| Jaeger | A trace visualization UI | Lets you *see* what a trace actually looks like |
| Kafka | A real-time message stream | How telemetry gets from "just happened" to "stored" without polling |
| Apache Pinot | A real-time OLAP database | Same category of tech OccamsHub's storage layer is built on |
| `query_errors_per_minute.py` | A time-bucketed SQL aggregation | The literal deliverable |
| `anomaly_detection.py` | Rolling mean/std anomaly flagging | A simple, honest version of SLO burn-rate-style alerting |

## Known rough edges (worth knowing about, not bugs to panic over)

- Pinot's real-time ingestion has a short delay (usually a few seconds)
  between a Kafka message being produced and it being queryable -- don't
  panic if `query_errors_per_minute.py` returns nothing in the first
  10-20 seconds after starting `load_test.py`.
- If `init_pinot.sh` fails with a connection error, Pinot's controller
  probably just needs more time to start -- wait another 20-30 seconds
  and re-run it. It's safe to re-run.
- This whole setup runs single-node/single-broker for every component.
  Real production Pinot and Kafka deployments run many nodes for both
  throughput and fault tolerance -- worth mentioning if it comes up in
  conversation, since "how would this need to change to run at scale"
  is exactly the kind of question a founder might ask.
