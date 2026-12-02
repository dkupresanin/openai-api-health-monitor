import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from healthcheck.classify import classify
from healthcheck.probe import CheckResult, ProbeConfig, Simulator, run_check
from healthcheck.stats import find_incidents, percentile, summarise


# ---------- classification ----------

def test_success_is_ok():
    assert classify(200).category == "ok"


def test_auth_error_is_not_retried():
    c = classify(401)
    assert c.category == "auth_error" and not c.retryable


def test_rate_limit_is_retried():
    c = classify(429)
    assert c.category == "rate_limited" and c.retryable


def test_5xx_is_server_error():
    for code in (500, 502, 503):
        assert classify(code).category == "server_error"


def test_no_response_timeout_vs_network():
    assert classify(None, "timeout").category == "timeout"
    assert classify(None, "network: dns").category == "network_error"


# ---------- retries ----------

def _fake(sequence):
    """Return a request function that replays (status, headers, error) tuples in order."""
    it = iter(sequence)
    return lambda cfg: next(it)


def test_retry_then_success():
    cfg = ProbeConfig(max_retries=2)
    r = run_check(cfg, request_fn=_fake([(503, {}, None), (200, {"x-request-id": "req_1"}, None)]),
                  sleep_fn=lambda s: None)
    assert r.ok and r.attempts == 2 and r.request_id == "req_1"


def test_auth_error_stops_immediately():
    cfg = ProbeConfig(max_retries=2)
    r = run_check(cfg, request_fn=_fake([(401, {}, None)]), sleep_fn=lambda s: None)
    assert r.category == "auth_error" and r.attempts == 1


def test_gives_up_after_max_retries():
    cfg = ProbeConfig(max_retries=2)
    r = run_check(cfg, request_fn=_fake([(500, {}, None)] * 3), sleep_fn=lambda s: None)
    assert r.category == "server_error" and r.attempts == 3


def test_respects_retry_after_header():
    waits = []
    cfg = ProbeConfig(max_retries=1)
    run_check(cfg, request_fn=_fake([(429, {"retry-after": "7"}, None), (200, {}, None)]),
              sleep_fn=waits.append)
    assert 7 <= waits[0] < 7.3


# ---------- stats ----------

def _result(ts, ok=True, category=None):
    return CheckResult(timestamp=ts, endpoint="GET /models", status=200 if ok else 500,
                       latency_ms=100.0, attempts=1, category="ok" if ok else (category or "server_error"),
                       retryable=not ok, hint="")


def test_percentile():
    assert percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 50) == 5
    assert percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 95) == 10
    assert percentile([], 95) == 0.0


def test_single_blip_is_not_an_incident():
    results = [_result(0), _result(60, ok=False), _result(120), _result(180)]
    assert find_incidents(results, fail_threshold=3) == []


def test_incident_opens_and_closes():
    results = [_result(0)] + [_result(60 * i, ok=False) for i in range(1, 5)] + [_result(300)]
    incidents = find_incidents(results, fail_threshold=3)
    assert len(incidents) == 1
    inc = incidents[0]
    assert inc.start == 60 and inc.end == 300 and inc.checks_failed == 4
    assert inc.duration_min == 4.0


def test_simulation_produces_two_incidents():
    results = list(Simulator(total_checks=1440).checks(ProbeConfig()))
    summary = summarise(results)
    causes = {i.main_category for i in summary["incidents"]}
    assert {"rate_limited", "server_error"} <= causes
    assert 90 < summary["availability_pct"] < 100
