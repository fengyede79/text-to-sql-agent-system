"""In-process runtime observability metrics collector (counters & P50/P95 latencies)."""

from __future__ import annotations

import threading
from collections import defaultdict, deque
from typing import Any


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return round(ordered[idx], 2)


class MetricsCollector:
    """Thread-safe collector for request counts, cache hits, security blocks, and latencies."""

    def __init__(self, max_samples: int = 1000) -> None:
        self._max_samples = max_samples
        self._lock = threading.Lock()
        self._counters: dict[str, int] = defaultdict(int)
        self._latencies_ms: dict[str, deque[float]] = defaultdict(
            lambda: deque(maxlen=self._max_samples)
        )

    def inc(self, name: str, value: int = 1) -> None:
        with self._lock:
            self._counters[name] += value

    def observe_latency(self, stage: str, elapsed_ms: float) -> None:
        with self._lock:
            self._latencies_ms[stage].append(float(elapsed_ms))

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            counters = dict(self._counters)
            latencies = {
                stage: {
                    "count": len(samples),
                    "p50_ms": _percentile(list(samples), 50),
                    "p95_ms": _percentile(list(samples), 95),
                }
                for stage, samples in self._latencies_ms.items()
            }

        total = counters.get("queries_total", 0)
        cache_hits = counters.get("cache_hits", 0)
        return {
            "counters": counters,
            "cache_hit_rate": round(cache_hits / total, 4) if total > 0 else 0.0,
            "latencies": latencies,
        }

    def reset(self) -> None:
        with self._lock:
            self._counters.clear()
            self._latencies_ms.clear()


metrics_collector = MetricsCollector()
