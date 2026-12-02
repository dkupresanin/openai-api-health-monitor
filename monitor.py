#!/usr/bin/env python3
"""OpenAI API Health Monitor.

Examples
  python monitor.py --simulate                 # demo: a simulated day, no API key needed
  python monitor.py --checks 60 --interval 30  # real checks every 30 s (needs OPENAI_API_KEY)
  python monitor.py --model gpt-4.1-mini       # end-to-end check with a tiny real request
"""

import argparse
import os
import sys
import time
from pathlib import Path

from healthcheck import alerts
from healthcheck.probe import ProbeConfig, Simulator, run_check
from healthcheck.report import build_report
from healthcheck.stats import summarise


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Monitor the health of the OpenAI API.")
    p.add_argument("--simulate", action="store_true", help="run a simulated day of traffic (no API key, no cost)")
    p.add_argument("--checks", type=int, default=None, help="number of checks (default: 60 real, 1440 simulated)")
    p.add_argument("--interval", type=float, default=30.0, help="seconds between real checks (default: 30)")
    p.add_argument("--model", default=None, help="also send a tiny request to this model (costs a fraction of a cent)")
    p.add_argument("--timeout", type=float, default=10.0, help="seconds before a check times out (default: 10)")
    p.add_argument("--fail-threshold", type=int, default=3, help="failures in a row that open an incident (default: 3)")
    p.add_argument("--out", default="output", help="folder for results.jsonl and report.html")
    return p.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    log_path = out / "results.jsonl"

    cfg = ProbeConfig(api_key=os.environ.get("OPENAI_API_KEY"), model=args.model, timeout=args.timeout)

    if args.simulate:
        n = args.checks or 1440           # one check a minute for 24 hours
        source = Simulator(total_checks=n).checks(cfg)
        print(f"Simulating {n} checks (one per minute over a day)...")
    else:
        if not cfg.api_key:
            print("OPENAI_API_KEY is not set. Set it, or try --simulate for a demo.", file=sys.stderr)
            return 2
        n = args.checks or 60
        source = _live_checks(cfg, n, args.interval)
        print(f"Running {n} live checks every {args.interval:.0f}s against {cfg.model or 'GET /models'}...")

    results = []
    streak = 0
    incident_start = None
    with log_path.open("w") as log:
        for r in source:
            results.append(r)
            log.write(r.to_json() + "\n")

            # Live alerting: open on N failures in a row, resolve on the next success.
            if r.ok:
                if incident_start is not None:
                    alerts.incident_resolved(incident_start, r.timestamp, streak)
                    incident_start = None
                streak = 0
            else:
                streak += 1
                if streak == 1:
                    first_fail = r.timestamp
                if streak == args.fail_threshold:
                    incident_start = first_fail
                    alerts.incident_opened(first_fail, r.category, r.hint, r.request_id)

            if not args.simulate:
                mark = "OK " if r.ok else "ERR"
                print(f"  {mark} {r.status or '---'} {r.latency_ms:>8.1f} ms  {r.category}")

    summary = summarise(results, args.fail_threshold)
    report_path = out / "report.html"
    report_path.write_text(build_report(results, summary, "OpenAI API Health Report"), encoding="utf-8")

    print(f"\nAvailability: {summary['availability_pct']}%   "
          f"p50: {summary['p50_ms']:.0f} ms   p95: {summary['p95_ms']:.0f} ms   "
          f"incidents: {len(summary['incidents'])}")
    if summary["errors_by_category"]:
        print("Errors:", ", ".join(f"{k}={v}" for k, v in summary["errors_by_category"].items()))
    print(f"Report: {report_path}\nRaw log: {log_path}")
    return 0


def _live_checks(cfg, n, interval):
    for i in range(n):
        yield run_check(cfg)
        if i < n - 1:
            time.sleep(interval)


if __name__ == "__main__":
    sys.exit(main())
