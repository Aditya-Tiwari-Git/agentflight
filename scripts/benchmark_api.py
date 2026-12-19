"""Small synthetic API timing probe. It writes demo runs; use a disposable DB."""

from __future__ import annotations

import argparse
import json
import statistics
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def request_json(url: str, *, method: str = "GET", body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    request = Request(
        url,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"} if data is not None else {},
    )
    with urlopen(request, timeout=30) as response:
        return json.loads(response.read())


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round((len(ordered) - 1) * fraction))]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://localhost:8000/api/v1")
    parser.add_argument("--runs", type=int, default=5, help="Number of demo runs (1..30)")
    args = parser.parse_args()
    if not 1 <= args.runs <= 30:
        parser.error("--runs must be between 1 and 30")

    base_url = args.base_url.rstrip("/")
    health = request_json(f"{base_url}/health")
    if health.get("status") != "ok" or health.get("database") != "ready":
        parser.error(f"API/database not healthy: {health!r}")

    durations: list[float] = []
    event_counts: list[int] = []
    for _ in range(args.runs):
        started = time.perf_counter()
        run = request_json(
            f"{base_url}/demo/runs",
            method="POST",
            body={"customer_id": "C-104"},
        )
        timeline = request_json(f"{base_url}/runs/{run['id']}/timeline")
        durations.append((time.perf_counter() - started) * 1000)
        event_counts.append(len(timeline.get("events", [])))

    print(f"runs={len(durations)} events_per_run={event_counts}")
    print(
        "elapsed_ms "
        f"median={statistics.median(durations):.2f} "
        f"p95={percentile(durations, 0.95):.2f} min={min(durations):.2f} max={max(durations):.2f}"
    )
    print("These are measurements from this invocation/environment, not a capacity claim.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (HTTPError, URLError, TimeoutError, KeyError, ValueError) as exc:
        raise SystemExit(f"benchmark failed: {exc}") from exc
