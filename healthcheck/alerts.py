"""Optional Slack alerts when an incident opens or recovers.

Set SLACK_WEBHOOK_URL to an incoming-webhook URL to enable. Without it,
alerts are printed to the console instead.
"""

import json
import os
import urllib.request
from datetime import datetime, timezone


def _fmt(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def send_alert(text: str) -> None:
    webhook = os.environ.get("SLACK_WEBHOOK_URL")
    if not webhook:
        print(f"[ALERT] {text}")
        return
    body = json.dumps({"text": text}).encode()
    req = urllib.request.Request(webhook, data=body, headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=5).read()
    except Exception as e:  # an alerting failure must never stop the monitor
        print(f"[ALERT not delivered: {e}] {text}")


def incident_opened(start: float, category: str, hint: str, request_id: str | None) -> None:
    send_alert(
        f":red_circle: OpenAI API incident opened at {_fmt(start)}\n"
        f"Type: {category}\nFirst step: {hint}\n"
        f"Last request ID (quote to OpenAI support): {request_id or 'n/a'}"
    )


def incident_resolved(start: float, end: float, failed_checks: int) -> None:
    minutes = round((end - start) / 60, 1)
    send_alert(
        f":large_green_circle: OpenAI API recovered at {_fmt(end)} "
        f"after {minutes} min ({failed_checks} failed checks)."
    )
