"""Build a single self-contained HTML report (no external libraries or CDNs)."""

import html
from datetime import datetime, timezone

from .probe import CheckResult


def _t(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M")


def _latency_chart(results: list[CheckResult], width=900, height=220) -> str:
    """Inline SVG: latency per check, failed checks marked in red."""
    if not results:
        return ""
    pad_l, pad_b, pad_t = 50, 25, 10
    plot_w, plot_h = width - pad_l - 10, height - pad_b - pad_t
    ok_lat = [r.latency_ms for r in results if r.ok] or [1]
    y_max = max(ok_lat) * 1.15
    n = len(results)

    def x(i):
        return pad_l + (i / max(n - 1, 1)) * plot_w

    def y(v):
        return pad_t + plot_h - min(v, y_max) / y_max * plot_h

    # One line segment per run of healthy checks, so the line breaks where checks failed.
    segments, current = [], []
    for i, r in enumerate(results):
        if r.ok:
            current.append(f"{x(i):.1f},{y(r.latency_ms):.1f}")
        elif current:
            segments.append(current)
            current = []
    if current:
        segments.append(current)
    lines = "".join(
        f'<polyline points="{" ".join(seg)}" fill="none" stroke="#3b6fd8" stroke-width="1.5"/>'
        for seg in segments
    )
    fails = "".join(
        f'<rect x="{x(i) - 1.5:.1f}" y="{pad_t}" width="3" height="{plot_h}" fill="#e5484d" opacity="0.35">'
        f"<title>{html.escape(r.category)} at {_t(r.timestamp)}</title></rect>"
        for i, r in enumerate(results) if not r.ok
    )
    ticks = "".join(
        f'<line x1="{pad_l}" x2="{width - 10}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="#e5e5e5"/>'
        f'<text x="{pad_l - 6}" y="{y(v) + 4:.1f}" text-anchor="end">{int(v)}</text>'
        for v in (0, y_max / 2, y_max)
    )
    return f"""
<svg viewBox="0 0 {width} {height}" width="100%" role="img" aria-label="Latency per check">
  <g font-size="11" fill="#666">{ticks}
    <text x="{pad_l}" y="{height - 6}">{_t(results[0].timestamp)}</text>
    <text x="{width - 10}" y="{height - 6}" text-anchor="end">{_t(results[-1].timestamp)}</text>
  </g>
  {fails}
  {lines}
</svg>"""


def build_report(results: list[CheckResult], summary: dict, title: str) -> str:
    s = summary
    err_rows = "".join(
        f"<tr><td>{html.escape(cat)}</td><td>{count}</td></tr>"
        for cat, count in s["errors_by_category"].items()
    ) or '<tr><td colspan="2">No errors</td></tr>'

    inc_rows = "".join(
        f"<tr><td>{_t(i.start)}</td><td>{_t(i.end) if i.end else 'ongoing'}</td>"
        f"<td>{i.duration_min if i.duration_min is not None else '-'}</td>"
        f"<td>{i.checks_failed}</td><td>{html.escape(i.main_category)}</td></tr>"
        for i in s["incidents"]
    ) or '<tr><td colspan="5">No incidents</td></tr>'

    recent_fail = [r for r in results if not r.ok][-10:][::-1]
    fail_rows = "".join(
        f"<tr><td>{_t(r.timestamp)}</td><td>{r.status or '-'}</td><td>{html.escape(r.category)}</td>"
        f"<td><code>{html.escape(r.request_id or '-')}</code></td><td>{html.escape(r.hint)}</td></tr>"
        for r in recent_fail
    ) or '<tr><td colspan="5">No failed checks</td></tr>'

    avail_class = "good" if s["availability_pct"] >= 99 else "warn" if s["availability_pct"] >= 95 else "bad"

    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<style>
  body {{ font-family: system-ui, -apple-system, Segoe UI, sans-serif; margin: 2rem auto; max-width: 960px;
         color: #1a1a1a; padding: 0 1rem; }}
  h1 {{ font-size: 1.5rem; margin-bottom: .25rem; }}
  .sub {{ color: #666; margin-top: 0; }}
  .tiles {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: .75rem; margin: 1.5rem 0; }}
  .tile {{ border: 1px solid #e5e5e5; border-radius: 8px; padding: .75rem 1rem; }}
  .tile b {{ display: block; font-size: 1.6rem; }}
  .tile span {{ color: #666; font-size: .85rem; }}
  .good b {{ color: #1f8a4c; }} .warn b {{ color: #b7791f; }} .bad b {{ color: #c53030; }}
  table {{ border-collapse: collapse; width: 100%; margin-bottom: 1.5rem; font-size: .9rem; }}
  th, td {{ text-align: left; padding: .45rem .6rem; border-bottom: 1px solid #eee; vertical-align: top; }}
  th {{ background: #fafafa; }}
  code {{ font-size: .8rem; }}
  h2 {{ font-size: 1.1rem; margin-top: 2rem; }}
</style></head><body>
<h1>{html.escape(title)}</h1>
<p class="sub">{s['total_checks']} checks from {_t(results[0].timestamp)} to {_t(results[-1].timestamp)} UTC</p>

<div class="tiles">
  <div class="tile {avail_class}"><b>{s['availability_pct']}%</b><span>availability</span></div>
  <div class="tile"><b>{s['p50_ms']:.0f} ms</b><span>median latency</span></div>
  <div class="tile"><b>{s['p95_ms']:.0f} ms</b><span>p95 latency</span></div>
  <div class="tile"><b>{len(s['incidents'])}</b><span>incidents</span></div>
  <div class="tile"><b>{s['recovered_by_retry']}</b><span>saved by retry</span></div>
</div>

<h2>Latency per check (red = failed check)</h2>
{_latency_chart(results)}

<h2>Incidents</h2>
<table><tr><th>Started</th><th>Recovered</th><th>Minutes</th><th>Failed checks</th><th>Main cause</th></tr>
{inc_rows}</table>

<h2>Errors by type</h2>
<table><tr><th>Category</th><th>Count</th></tr>{err_rows}</table>

<h2>Latest failed checks</h2>
<table><tr><th>Time</th><th>HTTP</th><th>Category</th><th>Request ID</th><th>First step</th></tr>
{fail_rows}</table>
</body></html>"""
