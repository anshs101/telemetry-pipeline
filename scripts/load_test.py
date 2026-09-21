"""
Continuously calls the demo app so there's an actual stream of telemetry
to analyze, rather than a single burst of requests.

Usage:
    python scripts/load_test.py
    (Ctrl+C to stop)
"""

import random
import time

import requests

APP_URL = "http://localhost:5000"
ENDPOINTS = ["browse", "checkout", "payment"]

# Weighting browse heaviest mirrors a real funnel -- most visits browse,
# fewer complete checkout, fewer still complete payment. This also means
# your error counts per endpoint will differ in a realistic way.
WEIGHTS = [0.6, 0.3, 0.1]


def main():
    print(f"Sending traffic to {APP_URL} -- press Ctrl+C to stop.")
    request_count = 0

    while True:
        endpoint = random.choices(ENDPOINTS, weights=WEIGHTS, k=1)[0]
        try:
            resp = requests.post(f"{APP_URL}/{endpoint}", timeout=5)
            request_count += 1
            if request_count % 20 == 0:
                print(f"Sent {request_count} requests so far...")
        except requests.exceptions.RequestException as e:
            print(f"Request failed: {e}")

        # Randomized delay between requests -- real traffic isn't perfectly
        # even, so this avoids an artificially uniform pattern.
        time.sleep(random.uniform(0.1, 0.6))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped.")
