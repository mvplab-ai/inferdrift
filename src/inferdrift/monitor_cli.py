"""`inferdrift monitor ...`: the dashboard, in a terminal. Talks to `inferdrift serve`."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from typing import Any

from .analytics import nice

COLOR = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
PAINT = {"pass": "32", "fail": "31", "inconclusive": "33", "error": "33"}
STATE_PAINT = {"Healthy": "32", "Got worse": "31", "Could not learn the baseline": "31", "Paused": "90"}
BLOCKS = "▁▂▃▄▅▆▇█"


def _c(text: str, code: str | None) -> str:
    return f"\033[{code}m{text}\033[0m" if COLOR and code else text


def _span(seconds: float) -> str:
    s = max(seconds, 0)
    return f"{max(1, round(s))} s" if s < 90 else f"{round(s / 60)} min" if s < 5400 else f"{round(s / 3600)} h" if s < 129600 else f"{round(s / 86400)} d"


def _pct(x: float | None) -> str:
    return "–" if x is None else f"{x * 100:.0f}%" if x in (0, 1) else f"{x * 100:.1f}%"


def _strip(history: list[dict[str, Any]], n: int = 30) -> str:
    """One mark per check, oldest to newest. Coloured blocks on a terminal, letters otherwise."""
    marks = {"pass": ".", "fail": "X"}
    return "".join(_c("▇", PAINT.get(e["status"])) if COLOR else marks.get(e["status"], "?") for e in history[-n:])


def _spark(series: list[float | None]) -> str:
    return "".join(" " if v is None else BLOCKS[min(7, int(v * 7.999))] for v in series[-30:])


class Server:
    def __init__(self, url: str, token: str | None):
        self.url, self.token = url.rstrip("/"), token

    def call(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        req = urllib.request.Request(self.url + path, method=method, data=json.dumps(body).encode() if body is not None else None)
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            sys.exit(f"{json.loads(e.read()).get('error', e.reason)}")
        except urllib.error.URLError as e:
            sys.exit(f"cannot reach the inferdrift server at {self.url} ({e.reason}). Start it with `inferdrift serve`.")


def _state(m: dict[str, Any]) -> str:
    word = m["stats"]["state"]
    return _c(f"{word:<28}", STATE_PAINT.get(word, "33"))


def _list(server: Server) -> int:
    monitors = server.call("GET", "/v1/monitors")["monitors"]
    if not monitors:
        print("Nothing is being watched. Start with: inferdrift monitor add --base-url URL --model NAME")
        return 0
    width = max(len(m["id"]) for m in monitors)
    print(f"{'ID':<{width}}  {'STATE':<28} {'HEALTHY':>7}  {'INCIDENTS':>9}  {'LAST CHECK':<11} HISTORY (oldest to newest)")
    for m in monitors:
        s = m["stats"]
        last = _span(time.time() - m["last_run"]) + " ago" if m["last_run"] else "never"
        print(f"{m['id']:<{width}}  {_state(m)} {_pct(s['healthy']):>7}  {len(s['incidents']):>9}  {last:<11} {_strip(m['history'])}")
    worse = sum(m["stats"]["state"] == "Got worse" for m in monitors)
    print(f"\n{len(monitors)} watched, {worse} worse than baseline. Details: inferdrift monitor show ID")
    return 1 if worse else 0


def _show(server: Server, mid: str) -> int:
    m = server.call("GET", f"/v1/monitors/{mid}")
    s, ep = m["stats"], m["endpoint"]
    print(f"{m['name']}  {_state(m).strip()}")
    print(f"{ep['model']} at {ep['base_url']}, checked every {m['interval_minutes']:g} min")
    if m.get("problem"):
        print(_c(m["problem"], "31"))
    if not m["history"]:
        return 0
    held = f" for {_span(time.time() - s['in_current_state_since'])}" if s["in_current_state_since"] else ""
    last = m["history"][-1]
    if last["status"] == "fail":
        print(f"\nWorse than the baseline{held}: {', '.join(nice(f) for f in last['failing'])}.")
    elif last["status"] == "pass":
        print(f"\nEvery test has matched the baseline{held}.")
    print(f"\n  {_pct(s['healthy'])} of checks matched the baseline   {len(s['incidents'])} incident(s)   "
          f"longest {_span(s['longest_incident_seconds']) if s['incidents'] else '–'}   {s['checks']} checks run")
    if s["breaks_most"]:
        print(f"  Breaks most often: {nice(s['breaks_most']['test'])}, in {s['breaks_most']['checks']} of {s['checks']} checks.")
    print(f"\n  {_strip(m['history'], 60)}")
    if s["incidents"]:
        print("\nIncidents")
        for i in reversed(s["incidents"][-6:]):
            word = _c("Ongoing ", "31") if i["open"] else "Resolved"
            print(f"  {word}  started {_span(time.time() - i['start'])} ago, {'so far' if i['open'] else 'lasted'} {_span(i['seconds'])} over {i['checks']} check(s)")
            print(f"            {', '.join(nice(f) for f in i['failing'])}")
    print(f"\n{'Test':<36} {'Latest':>7} {'Lowest':>7}  Pass rate over time")
    for name, t in s["tests"].items():
        bad = name in last["failing"]
        latest = _c(f"{_pct(t['latest']):>7}", "31" if bad else "32")
        print(f"{nice(name):<36} {latest} {_pct(t['lowest']):>7}  {_c(_spark(t['series']), '31' if bad else None)}")
    print(f"\nFull report of the last check: {server.url}/v1/jobs/{last['job_id']}")
    return 1 if s["state"] == "Got worse" else 0


def run(args: argparse.Namespace) -> int:
    server = Server(args.server, os.environ.get(args.token_env))
    if args.action == "list":
        return _list(server)
    if args.action == "show":
        return _show(server, args.id)
    if args.action == "add":
        endpoint: dict[str, Any] = {"base_url": args.base_url, "model": args.model}
        if args.api_key_env:
            key = os.environ.get(args.api_key_env)
            if not key:
                sys.exit(f"environment variable {args.api_key_env} is not set")
            endpoint["api_key"] = key
        if args.extra_body:
            try:
                endpoint["extra_body"] = json.loads(args.extra_body)
            except ValueError as e:
                sys.exit(f"--extra-body is not valid JSON: {e}")
        m = server.call("POST", "/v1/monitors", {
            "name": args.name, "endpoint": endpoint, "interval_minutes": args.every, "baseline_runs": args.runs,
            "webhook_url": args.webhook, "checks": None if args.checks == "all" else args.checks.split(","),
        })
        print(f"Watching {m['name']} as '{m['id']}'. Learning the baseline now; checks start when it finishes.")
        return 0
    if args.action == "rm":
        server.call("DELETE", f"/v1/monitors/{args.id}")
        print(f"Stopped watching {args.id}.")
        return 0
    m = server.call("POST", f"/v1/monitors/{args.id}/{args.action}", {})
    print(f"{m['id']}: {m['stats']['state']}" + (", check started" if args.action == "run" else ""))
    return 0
