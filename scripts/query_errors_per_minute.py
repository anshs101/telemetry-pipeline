"""
Runs the count errors per minute.

Pinot exposes a simple REST endpoint on the BROKER (not the controller) for
running SQL queries -- no special client library needed, just a POST
request with the SQL in the body.

Usage:
    python scripts/query_errors_per_minute.py
"""

import json

import requests

PINOT_BROKER_URL = "http://localhost:8099/query/sql"

QUERY = """
SELECT
  DATETIMECONVERT(event_ts, '1:MILLISECONDS:EPOCH', '1:MINUTES:EPOCH', '1:MINUTES') AS minute_bucket,
  COUNT(*) AS error_count
FROM telemetry_events
WHERE status = 'ERROR'
GROUP BY minute_bucket
ORDER BY minute_bucket
LIMIT 1000
"""


def run_query(sql):
    response = requests.post(PINOT_BROKER_URL, json={"sql": sql})
    response.raise_for_status()
    return response.json()


def main():
    result = run_query(QUERY)

    # Pinot's response nests the actual rows under resultTable -> rows,
    # with column names listed separately under dataSchema.
    rows = result.get("resultTable", {}).get("rows", [])
    columns = result.get("resultTable", {}).get("dataSchema", {}).get("columnNames", [])

    if not rows:
        print("No error rows found yet -- make sure load_test.py has been running for a bit.")
        return

    print(f"{columns[0]:>15}  {columns[1]:>12}")
    for row in rows:
        print(f"{row[0]:>15}  {row[1]:>12}")


if __name__ == "__main__":
    main()
