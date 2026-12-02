"""Send one health check to the OpenAI API (or simulate one).

Uses only the Python standard library, so every HTTP detail is visible:
status codes, headers such as x-request-id, timeouts and retries.
"""

import json
import random
import socket
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, asdict, field

from .classify import classify

API_BASE = "https://api.openai.com/v1"


@dataclass
class CheckResult:
    timestamp: float                 # Unix time the check started
    endpoint: str                    # what was called, e.g. "GET /models"
    status: int | None               # final HTTP status (None = no response)
    latency_ms: float                # total time including retries
    attempts: int                    # 1 = first try worked, >1 = retried
    category: str                    # from classify()
    retryable: bool
    hint: str
    request_id: str | None = None    # x-request-id: quote this to OpenAI support
    ratelimit_remaining: str | None = None
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.category == "ok"

    def to_json(self) -> str:
        return json.dumps(asdict(self))


@dataclass
class ProbeConfig:
    api_key: str | None = None
    model: str | None = None         # None = free GET /models; set = tiny real request
    timeout: float = 10.0
    max_retries: int = 2
    base_backoff: float = 1.0        # seconds; doubles on each retry


def _single_request(cfg: ProbeConfig) -> tuple[int | None, dict, str | None]:
    """Make one HTTP call. Returns (status, headers, error_name)."""
    if cfg.model:
        url = f"{API_BASE}/responses"
        body = json.dumps({"model": cfg.model, "input": "ping", "max_output_tokens": 16}).encode()
        method = "POST"
    else:
        url = f"{API_BASE}/models"
        body = None
        method = "GET"

    req = urllib.request.Request(url, data=body, method=method)
    req.add_header("Authorization", f"Bearer {cfg.api_key or ''}")
    req.add_header("Content-Type", "application/json")

    try:
        with urllib.request.urlopen(req, timeout=cfg.timeout) as resp:
            resp.read()
            return resp.status, dict(resp.headers), None
    except urllib.error.HTTPError as e:      # server answered with 4xx/5xx
        return e.code, dict(e.headers or {}), None
    except (socket.timeout, TimeoutError):
        return None, {}, "timeout"
    except urllib.error.URLError as e:
        if isinstance(e.reason, (socket.timeout, TimeoutError)):
            return None, {}, "timeout"
        return None, {}, f"network: {e.reason}"


def run_check(cfg: ProbeConfig, request_fn=None, sleep_fn=time.sleep) -> CheckResult:
    """Run one check with retries and exponential backoff.

    request_fn and sleep_fn can be swapped out (simulation and tests).
    """
    request_fn = request_fn or _single_request
    endpoint = "POST /responses" if cfg.model else "GET /models"
    started = time.time()
    t0 = time.perf_counter()

    attempts = 0
    while True:
        attempts += 1
        status, headers, error = request_fn(cfg)
        result = classify(status, "timeout" if error == "timeout" else error)

        if result.category == "ok" or not result.retryable or attempts > cfg.max_retries:
            break

        # Respect Retry-After if the server sent one, otherwise back off exponentially with jitter.
        retry_after = headers.get("retry-after") or headers.get("Retry-After")
        delay = float(retry_after) if retry_after else cfg.base_backoff * (2 ** (attempts - 1))
        sleep_fn(delay + random.uniform(0, 0.25))

    headers_lower = {k.lower(): v for k, v in headers.items()}
    return CheckResult(
        timestamp=started,
        endpoint=endpoint,
        status=status,
        latency_ms=round((time.perf_counter() - t0) * 1000, 1),
        attempts=attempts,
        category=result.category,
        retryable=result.retryable,
        hint=result.hint,
        request_id=headers_lower.get("x-request-id"),
        ratelimit_remaining=headers_lower.get("x-ratelimit-remaining-requests"),
        error=error,
    )


# --------------------------------------------------------------------------- #
# Simulation: realistic traffic with no API key and no cost.                  #
# --------------------------------------------------------------------------- #

@dataclass
class Simulator:
    """Generates a believable day of API behaviour, including two incidents.

    - mostly healthy responses with normal latency jitter
    - a burst of 429 rate-limit errors
    - a short 5xx outage window
    - occasional one-off timeouts that succeed on retry
    """
    total_checks: int
    seed: int = 42
    start_time: float = field(default_factory=lambda: time.time() - 24 * 3600)
    interval: float = 60.0
    _i: int = 0

    def __post_init__(self):
        self.rng = random.Random(self.seed)
        n = self.total_checks
        self.rate_limit_window = range(int(n * 0.30), int(n * 0.30) + max(4, n // 40))
        self.outage_window = range(int(n * 0.70), int(n * 0.70) + max(5, n // 30))

    def checks(self, cfg: ProbeConfig):
        self._timeout_ms = cfg.timeout * 1000
        for i in range(self.total_checks):
            self._i = i
            result = run_check(cfg, request_fn=self._fake_request, sleep_fn=lambda s: None)
            # Replace wall-clock values with simulated ones so the report looks like a real day.
            result.timestamp = self.start_time + i * self.interval
            result.latency_ms = self._latency(result)
            yield result

    def _fake_request(self, cfg):
        i, rng = self._i, self.rng
        req_id = f"req_{rng.getrandbits(64):016x}"
        if i in self.outage_window:
            return rng.choice([500, 502, 503]), {"x-request-id": req_id}, None
        if i in self.rate_limit_window:
            return 429, {"x-request-id": req_id, "retry-after": "2",
                         "x-ratelimit-remaining-requests": "0"}, None
        if rng.random() < 0.03:
            return None, {}, "timeout"
        return 200, {"x-request-id": req_id,
                     "x-ratelimit-remaining-requests": str(rng.randint(4000, 5000))}, None

    def _latency(self, result):
        base = self.rng.lognormvariate(5.6, 0.35)          # ~270 ms median
        if result.category == "timeout":
            return round(self._timeout_ms * result.attempts, 1)
        # Each retry adds roughly one backoff period to the total time.
        return round(base * result.attempts + (result.attempts - 1) * 1000, 1)
