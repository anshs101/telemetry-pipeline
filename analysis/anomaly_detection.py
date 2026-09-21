"""
Goes one step past "count errors per minute" into actual statistical
analysis: is any given minute's error count ABNORMAL relative to recent
history?

Rolling window, not a single global average, because system behavior
naturally drifts over the course of a day -- comparing every minute
against a single fixed average would flag normal daily patterns as
"anomalies." A rolling window adapts to recent conditions instead.

Usage:
    pip install pandas requests
    python analysis/anomaly_detection.py
"""

import requests
import pandas as pd

PINOT_BROKER_URL = "http://localhost:8099/query/sql"

# Every event (not just errors) bucketed by minute, split by status, so we
# can compute an error RATE per minute, not just a raw error count --
# a rate is more meaningful, since a busy minute naturally has more errors
# in absolute terms even at a constant failure rate.
QUERY = """
SELECT
  DATETIMECONVERT(event_ts, '1:MILLISECONDS:EPOCH', '1:MINUTES:EPOCH', '1:MINUTES') AS minute_bucket,
  status,
  COUNT(*) AS event_count
FROM telemetry_events
GROUP BY minute_bucket, status
ORDER BY minute_bucket
LIMIT 10000
"""

ROLLING_WINDOW_MINUTES = 5
ANOMALY_THRESHOLD_STD_DEVS = 2.0


def fetch_data():
    response = requests.post(PINOT_BROKER_URL, json={"sql": QUERY})
    response.raise_for_status()
    result = response.json()
    rows = result.get("resultTable", {}).get("rows", [])
    return pd.DataFrame(rows, columns=["minute_bucket", "status", "event_count"])


def compute_error_rate_per_minute(df):
    # Pivot so each minute has one row, with separate SUCCESS/ERROR columns.
    pivoted = df.pivot_table(
        index="minute_bucket", columns="status", values="event_count", fill_value=0
    ).reset_index()

    for col in ["SUCCESS", "ERROR"]:
        if col not in pivoted.columns:
            pivoted[col] = 0

    pivoted["total"] = pivoted["SUCCESS"] + pivoted["ERROR"]
    pivoted["error_rate"] = pivoted["ERROR"] / pivoted["total"].replace(0, pd.NA)
    pivoted = pivoted.sort_values("minute_bucket").reset_index(drop=True)
    return pivoted


def flag_anomalies(df):
    df["rolling_mean"] = df["error_rate"].rolling(
        window=ROLLING_WINDOW_MINUTES, min_periods=2
    ).mean()
    df["rolling_std"] = df["error_rate"].rolling(
        window=ROLLING_WINDOW_MINUTES, min_periods=2
    ).std()

    df["is_anomaly"] = (
        (df["error_rate"] - df["rolling_mean"]).abs()
        > ANOMALY_THRESHOLD_STD_DEVS * df["rolling_std"]
    )
    return df


def main():
    df = fetch_data()
    if df.empty:
        print("No data yet -- run load_test.py for a few minutes first.")
        return

    df = compute_error_rate_per_minute(df)
    df = flag_anomalies(df)

    print(df[["minute_bucket", "ERROR", "total", "error_rate", "is_anomaly"]].to_string(index=False))

    anomalies = df[df["is_anomaly"] == True]
    if not anomalies.empty:
        print(f"\n{len(anomalies)} anomalous minute(s) flagged (>{ANOMALY_THRESHOLD_STD_DEVS} std devs from rolling mean):")
        print(anomalies[["minute_bucket", "error_rate"]].to_string(index=False))
    else:
        print("\nNo anomalies flagged yet -- try running load_test.py longer, or lowering ANOMALY_THRESHOLD_STD_DEVS.")


if __name__ == "__main__":
    main()
