"""
Computes Error Rate and Latency SLIs (Service Level Indicators) across
three trailing windows: 1 hour, 1 week, 1 month.

Core SLI definition (Google SRE book convention):
    SLI = (good events / valid events) * 100

Error rate SLI:
    "good" = a request that did NOT fail
    SLI = successful_requests / total_requests * 100

Latency SLI:
    "good" = a request faster than a chosen threshold (LATENCY_THRESHOLD_MS)
    SLI = requests_under_threshold / total_requests * 100

Windows are TRAILING (rolling backward from right now), not fixed
calendar buckets -- a real problem on the last day of a month shouldn't
reset just because the calendar flips. Pinot's ago() function computes
"N milliseconds before now" directly in SQL, which is what makes trailing
windows straightforward to query.
"""

import requests

PINOT_BROKER_URL = "http://localhost:8099/query/sql"

# Threshold for what counts as "fast enough". In a real system this would
# be chosen based on actual user-experience research or existing
# performance data -- not guessed. 200ms is a common rule-of-thumb
# starting point for API-style endpoints, adjust freely.
LATENCY_THRESHOLD_MS = 200

# Pinot's ago() argument uses ISO-8601 duration syntax:
#   PT1H  = 1 hour   PT = "period of time", H = hours
#   P7D   = 7 days   P = "period", D = days
#   P30D  = 30 days  (used as a practical stand-in for "1 month" --
#                     calendar months vary in length, 30D is the common
#                     convention for a trailing "month" window)
WINDOWS = {
    "1 hour": "PT1H",
    "1 week": "P7D",
    "1 month (30d)": "P30D",
}

SLI_QUERY_TEMPLATE = """
SELECT
  COUNT(*) AS total_requests,
  SUM(CASE WHEN status = 'SUCCESS' THEN 1 ELSE 0 END) AS good_requests,
  SUM(CASE WHEN latency_ms <= {threshold} THEN 1 ELSE 0 END) AS fast_requests
FROM telemetry_events
WHERE event_ts > ago('{window}')
"""


def run_query(sql):
    response = requests.post(PINOT_BROKER_URL, json={"sql": sql})
    response.raise_for_status()
    return response.json()


def compute_slis_for_window(window_duration):
    sql = SLI_QUERY_TEMPLATE.format(threshold=LATENCY_THRESHOLD_MS, window=window_duration)
    result = run_query(sql)
    rows = result.get("resultTable", {}).get("rows", [])

    if not rows or rows[0][0] == 0:
        return None  # no data in this window yet

    total, good, fast = rows[0]
    error_rate_sli = (good / total) * 100
    latency_sli = (fast / total) * 100
    return {
        "total_requests": total,
        "error_rate_sli": error_rate_sli,
        "latency_sli": latency_sli,
    }


def main():
    print(f"Latency threshold for 'good': <= {LATENCY_THRESHOLD_MS}ms\n")
    print(f"{'Window':<16}{'Requests':>10}{'Error Rate SLI':>18}{'Latency SLI':>15}")
    print("-" * 60)

    for label, duration in WINDOWS.items():
        result = compute_slis_for_window(duration)
        if result is None:
            print(f"{label:<16}{'—':>10}{'no data yet':>18}{'':>15}")
            continue

        print(
            f"{label:<16}"
            f"{result['total_requests']:>10}"
            f"{result['error_rate_sli']:>17.2f}%"
            f"{result['latency_sli']:>14.2f}%"
        )

    print(
        "\nNote: the 1-week and 1-month windows will show identical or "
        "near-identical numbers to the 1-hour window until you actually "
        "have that much historical data accumulated -- this is expected, "
        "not a bug. See the README note on backfilling test data if you "
        "want to validate the longer windows before real data exists."
    )


if __name__ == "__main__":
    main()
