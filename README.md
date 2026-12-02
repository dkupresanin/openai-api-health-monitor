# OpenAI API Health Monitor

A lightweight synthetic monitor for applications that depend on the OpenAI API. It checks the API on a schedule, measures latency, classifies every failure, retries what is worth retrying, detects incidents, sends alerts and produces a self-contained HTML report.

Built from the support engineer's point of view: every failure comes with its category, a first troubleshooting step from the [runbook](RUNBOOK.md), and the `x-request-id` to quote when escalating to OpenAI support.

![Sample report](docs/report-screenshot.png)

## Features

- **Error classification**: authentication, permissions, rate limits, server errors, timeouts and network failures, each mapped to a runbook section
- **Smart retries**: exponential backoff with jitter, honours `Retry-After`, never retries errors that cannot succeed (such as a bad API key)
- **Incident detection**: opens an incident after N consecutive failures and closes it on recovery, so single blips do not page anyone
- **Alerts**: optional Slack notifications when an incident opens and resolves
- **Reporting**: availability, p50/p95/p99 latency, error breakdown, incident timeline and latency chart in one HTML file
- **Simulation mode**: a realistic day of traffic, including a rate-limit burst and a 5xx outage, with no API key and no cost
- **No dependencies**: Python standard library only

## Quick start

Requires Python 3.10 or newer.

```bash
git clone https://github.com/<your-username>/openai-api-health-monitor.git
cd openai-api-health-monitor

# Demo: simulate 24 hours of checks, no API key needed
python monitor.py --simulate
# Open output/report.html in a browser
```

### Monitor the real API

```bash
export OPENAI_API_KEY="sk-..."

# Free check: lists models (verifies auth, connectivity and latency)
python monitor.py --checks 60 --interval 30

# End-to-end check: a tiny real request to a model (costs a fraction of a cent per check)
python monitor.py --model gpt-4.1-mini --checks 20 --interval 60
```

### Slack alerts (optional)

```bash
export SLACK_WEBHOOK_URL="https://hooks.slack.com/services/..."
```

Without a webhook, alerts are printed to the console.

## Options

| Option | Default | Description |
| --- | --- | --- |
| `--simulate` | off | Simulated day of traffic, no key needed |
| `--checks` | 60 live / 1440 simulated | Number of checks |
| `--interval` | 30 | Seconds between live checks |
| `--model` | none | Also send a tiny request to this model |
| `--timeout` | 10 | Seconds before a check times out |
| `--fail-threshold` | 3 | Consecutive failures that open an incident |
| `--out` | `output` | Folder for `results.jsonl` and `report.html` |

## How it works

```
monitor.py              command line, live alerting loop
healthcheck/
  probe.py              sends one check (or simulates it), retries with backoff
  classify.py           HTTP status -> category, retryable?, first troubleshooting step
  stats.py              availability, latency percentiles, incident detection
  alerts.py             Slack or console alerts
  report.py             self-contained HTML report with an SVG chart
tests/                  unit tests (pytest)
RUNBOOK.md              troubleshooting steps for each error category
```

Each check writes one JSON line to `output/results.jsonl`, so results can be loaded into Grafana, Kibana or any log tool.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

## Licence

MIT
