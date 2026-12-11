"""Compute server-side timing and billing metrics from JSON Lines on stdin."""

import json
import math
import statistics
import sys
from collections import Counter


def summarize(lines):
    timings = []
    totals = Counter()
    statuses = Counter()
    missing = 0
    repeats = 0
    calls = set()
    for line in lines:
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict) or not event.get("trace_id"):
            continue
        if event.get("type") == "usage":
            key = (event["trace_id"], event["stage"])
            if key in calls:
                repeats += 1
            calls.add(key)
            continue
        status = event.get("status")
        if status not in ("completed", "error", "cancelled"):
            continue
        statuses[event.get("code", status)] += 1
        if status == "completed":
            timings.append(event["ms"])
        if event.get("estimated_cost") is None:
            missing += 1
        else:
            totals[event["currency"]] += event["estimated_cost"]
    timings.sort()
    return {
        "statuses": statuses,
        "repeats": repeats,
        "unknown_cost": missing,
        "estimated_cost": totals,
        "median_ms": statistics.median(timings) if timings else None,
        "p95_ms": timings[math.ceil(0.95 * len(timings)) - 1] if timings else None,
    }


if __name__ == "__main__":
    print(json.dumps(summarize(sys.stdin), indent=2, ensure_ascii=False))
