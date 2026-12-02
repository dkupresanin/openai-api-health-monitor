"""Summarise a run: availability, latency percentiles, error mix and incidents."""

from collections import Counter
from dataclasses import dataclass

from .probe import CheckResult


@dataclass
class Incident:
    start: float          # timestamp of the first failed check
    end: float | None     # timestamp of the first healthy check after it (None = still open)
    checks_failed: int
    main_category: str    # most common failure type during the incident

    @property
    def duration_min(self) -> float | None:
        return None if self.end is None else round((self.end - self.start) / 60, 1)


def percentile(values: list[float], p: float) -> float:
    """Nearest-rank percentile, e.g. p=95 for p95. Returns 0 for an empty list."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, round(p / 100 * len(ordered)))
    return ordered[min(rank, len(ordered)) - 1]


def find_incidents(results: list[CheckResult], fail_threshold: int = 3) -> list[Incident]:
    """An incident opens after `fail_threshold` failures in a row and closes on the next success.

    Single blips (one timeout that clears) are ignored, which keeps alerts meaningful.
    """
    incidents: list[Incident] = []
    streak: list[CheckResult] = []
    open_incident: Incident | None = None

    for r in results:
        if not r.ok:
            streak.append(r)
            if open_incident is None and len(streak) >= fail_threshold:
                open_incident = Incident(streak[0].timestamp, None, len(streak), "")
            elif open_incident is not None:
                open_incident.checks_failed += 1
        else:
            if open_incident is not None:
                open_incident.end = r.timestamp
                open_incident.main_category = Counter(s.category for s in streak).most_common(1)[0][0]
                incidents.append(open_incident)
                open_incident = None
            streak = []

    if open_incident is not None:
        open_incident.main_category = Counter(s.category for s in streak).most_common(1)[0][0]
        incidents.append(open_incident)
    return incidents


def summarise(results: list[CheckResult], fail_threshold: int = 3) -> dict:
    total = len(results)
    ok = [r for r in results if r.ok]
    healthy_latency = [r.latency_ms for r in ok]
    return {
        "total_checks": total,
        "successful": len(ok),
        "availability_pct": round(100 * len(ok) / total, 2) if total else 0.0,
        "p50_ms": percentile(healthy_latency, 50),
        "p95_ms": percentile(healthy_latency, 95),
        "p99_ms": percentile(healthy_latency, 99),
        "recovered_by_retry": sum(1 for r in ok if r.attempts > 1),
        "errors_by_category": dict(Counter(r.category for r in results if not r.ok).most_common()),
        "incidents": find_incidents(results, fail_threshold),
    }
