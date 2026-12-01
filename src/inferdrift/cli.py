"""Command line entry point."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path

from . import __version__, api
from .checks import BY_NAME, Options
from .report import render

EXIT = {"pass": 0, "inconclusive": 0, "fail": 1, "error": 2}


def _endpoint_args(p: argparse.ArgumentParser, required: bool) -> None:
    p.add_argument("--base-url", required=required, help="OpenAI-compatible base URL, e.g. http://localhost:8000/v1")
    p.add_argument("--model", required=required, help="model name to send")
    p.add_argument("--api-key-env", default="INFERDRIFT_API_KEY", help="environment variable holding the API key (default: %(default)s)")
    p.add_argument("--checks", default="all", help=f"comma-separated subset of: {', '.join(BY_NAME)}")
    p.add_argument("--extra-body", metavar="JSON", help='extra fields for every request, e.g. \'{"reasoning_effort": "none"}\' to turn reasoning off')
    p.add_argument("--concurrency", type=int, default=8)
    p.add_argument("--timeout", type=float, default=300.0, help="seconds per request")
    p.add_argument("--evidence-dir", default=".inferdrift/runs", help="where raw requests and responses are logged")
    p.add_argument("--json", dest="json_out", help="also write the report as JSON to this path")
    p.add_argument("-v", "--verbose", action="store_true", help="list failing items for every metric")
    p.add_argument("-q", "--quiet", action="store_true", help="no progress output")


def _option_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--seed", type=int, default=1234)
    p.add_argument("--context-window", type=int, help="claimed context window in tokens (read from /models when omitted)")
    p.add_argument("--max-output", type=int, default=1024, help="output length the contract check asks for")
    p.add_argument("--long-max-tokens", type=int, default=4096, help="token limit for the long-output tasks")
    p.add_argument("--answer-max-tokens", type=int, default=2048, help="token limit for tool-call and capability answers")
    p.add_argument("--exec-code", action="store_true", help="run model-written code locally for the code canaries")


def _tuning_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--max-rounds", type=int, default=5, help="stop after this many rounds even if still unsure")
    p.add_argument("--alpha", type=float, default=0.01, help="false-alarm rate per metric")
    p.add_argument("--beta", type=float, default=0.05, help="chance of missing a drop of --delta")
    p.add_argument("--delta", type=float, default=0.10, help="smallest drop in pass rate worth alerting on")
    p.add_argument("--floor", action="append", default=[], metavar="METRIC=RATE", help="also fail if a metric is below this rate, e.g. tools.schema=0.95")
    p.add_argument("--strict", action="store_true", help="treat an inconclusive result as a failure")


def _floors(values: list[str]) -> dict[str, float]:
    out = {}
    for v in values:
        name, _, rate = v.partition("=")
        out[name] = float(rate)
    return out


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="inferdrift", description="Canary checks for LLM endpoints.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command", required=True)

    b = sub.add_parser("baseline", help="record how an endpoint behaves while it is known to be good")
    _endpoint_args(b, True)
    _option_args(b)
    b.add_argument("--runs", type=int, default=20, help="how many times to run each sampled check (default: %(default)s)")
    b.add_argument("-o", "--output", default="inferdrift-baseline.json")

    c = sub.add_parser("check", help="compare an endpoint with a baseline; exit 1 if it got worse")
    _endpoint_args(c, False)
    c.add_argument("--baseline", default="inferdrift-baseline.json")

    r = sub.add_parser("run", help="run every check once with no baseline")
    _endpoint_args(r, True)
    _option_args(r)
    r.add_argument("--floor", action="append", default=[], metavar="METRIC=RATE")

    m = sub.add_parser("compare", help="compare an endpoint with a live reference endpoint; exit 1 if it is worse")
    _endpoint_args(m, True)
    _option_args(m)
    m.add_argument("--ref-base-url", required=True, help="endpoint serving what the target should be serving")
    m.add_argument("--ref-model", help="model name on the reference (default: same as --model)")
    m.add_argument("--ref-api-key-env", help="environment variable with the reference API key (default: same as --api-key-env)")
    m.add_argument("--runs", type=int, default=5, help="how many times to sample the reference (default: %(default)s)")

    s = sub.add_parser("serve", help="serve the web UI and HTTP API")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8400)
    s.add_argument("--data-dir", default=".inferdrift", help="where baselines, job reports and evidence are stored")
    s.add_argument("--token-env", default="INFERDRIFT_SERVER_TOKEN", help="environment variable with the bearer token clients must send")
    s.add_argument("--investigate-cmd", default=os.environ.get("INFERDRIFT_INVESTIGATE_CMD"),
                   help="shell command that receives a failed report as JSON on stdin and prints a write-up (default: $INFERDRIFT_INVESTIGATE_CMD)")

    for q in (c, m):
        _tuning_args(q)

    w = sub.add_parser("watch", help="check against a baseline on a schedule; alert a webhook when it gets worse")
    _endpoint_args(w, False)
    w.add_argument("--baseline", default="inferdrift-baseline.json")
    w.add_argument("--every", type=float, default=60, metavar="MINUTES", help="minutes between checks (default: %(default)s)")
    w.add_argument("--webhook", help="URL to POST to when the endpoint gets worse or recovers (Slack incoming webhooks work)")
    _tuning_args(w)

    mo = sub.add_parser("monitor", help="manage watched endpoints on a running `inferdrift serve`")
    mo.add_argument("--server", default=os.environ.get("INFERDRIFT_SERVER", "http://127.0.0.1:8400"), help="server URL (default: %(default)s)")
    mo.add_argument("--token-env", default="INFERDRIFT_SERVER_TOKEN")
    ms = mo.add_subparsers(dest="action", required=True)
    ms.add_parser("list", help="every watched endpoint with its state, history and figures")
    ma = ms.add_parser("add", help="start watching an endpoint")
    ma.add_argument("--base-url", required=True)
    ma.add_argument("--model", required=True)
    ma.add_argument("--name")
    ma.add_argument("--every", type=float, default=60, metavar="MINUTES")
    ma.add_argument("--runs", type=int, default=20, help="passes used to learn the baseline")
    ma.add_argument("--webhook")
    ma.add_argument("--api-key-env", help="local environment variable holding the endpoint's API key")
    ma.add_argument("--extra-body", metavar="JSON")
    ma.add_argument("--checks", default="all")
    for name, text in (("show", "figures, incidents and per-test trend"), ("run", "check now"), ("pause", "stop checking"), ("resume", "start checking again"),
                       ("rebaseline", "learn a new baseline"), ("rm", "stop watching")):
        ms.add_parser(name, help=text).add_argument("id")

    sub.add_parser("methods", help="list the checks that --checks can select")
    dg = sub.add_parser("diagnose", help="print the likely causes for a saved report (report.json)")
    dg.add_argument("report")

    f = sub.add_parser("fake", help="serve a fake endpoint for trying inferdrift without a model")
    f.add_argument("--fault", default="healthy")
    f.add_argument("--port", type=int, default=8399)
    return p


async def _watch(args: argparse.Namespace, endpoint, tuning, checks) -> int:
    from . import alerts

    path = Path(args.baseline)
    if not path.exists():
        sys.exit(f"baseline file not found: {path}. Create one with `inferdrift baseline`.")
    data = json.loads(path.read_text())
    target = endpoint(args.base_url or data["base_url"], args.model or data["model"])
    previous = None
    print(f"watching {target.model} at {target.base_url} every {args.every:g} min. Ctrl-C to stop.", flush=True)
    while True:
        run_dir = Path(args.evidence_dir) / time.strftime("%Y%m%d-%H%M%S-watch")
        try:
            report = await api.acheck(data, target, checks=checks, evidence_dir=run_dir, **tuning())
            status, bad = report.status, alerts.failing(report.to_dict())
            (run_dir / "report.json").write_text(json.dumps(report.to_dict(), indent=1))
        except Exception as e:  # keep watching through endpoint outages
            status, bad = "error", [f"{type(e).__name__}: {e}"]
        print(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {status.upper():<12} {', '.join(bad)}  {run_dir}", flush=True)
        event = alerts.transition(previous, status)
        if event and args.webhook:
            failed = alerts.send(args.webhook, alerts.message(event, target.model, target.model, target.base_url, bad), event=event, failing=bad)
            if failed:
                print(f"  could not deliver the alert: {failed}", file=sys.stderr, flush=True)
        if status in ("pass", "fail"):
            previous = status
        await asyncio.sleep(args.every * 60)


async def _main(args: argparse.Namespace) -> int:
    checks = None if args.checks == "all" else args.checks.split(",")
    run_dir = Path(args.evidence_dir) / time.strftime(f"%Y%m%d-%H%M%S-{args.command}")
    progress = (lambda s: None) if args.quiet else (lambda s: print(f"  {s}", file=sys.stderr, flush=True))
    common = dict(checks=checks, evidence_dir=run_dir, progress=progress)
    key = os.environ.get(args.api_key_env)
    tuning = lambda: dict(max_rounds=args.max_rounds, alpha=args.alpha, beta=args.beta, delta=args.delta, floors=_floors(args.floor))
    options = lambda: Options(args.seed, args.context_window, args.max_output, args.long_max_tokens, args.answer_max_tokens, args.exec_code, _floors(getattr(args, "floor", [])))
    try:
        extra = json.loads(args.extra_body) if args.extra_body else None
    except ValueError as e:
        sys.exit(f"--extra-body is not valid JSON: {e}")
    endpoint = lambda url, model: api.Endpoint(url, model, key, args.concurrency, args.timeout, extra)

    try:
        if args.command == "baseline":
            data, report = await api.abaseline(endpoint(args.base_url, args.model), runs=args.runs, options=options(), **common)
            Path(args.output).write_text(json.dumps(data, indent=1))
        elif args.command == "watch":
            return await _watch(args, endpoint, tuning, checks)
        elif args.command == "check":
            path = Path(args.baseline)
            if not path.exists():
                sys.exit(f"baseline file not found: {path}. Create one with `inferdrift baseline`.")
            data = json.loads(path.read_text())
            target = endpoint(args.base_url or data["base_url"], args.model or data["model"])
            report = await api.acheck(data, target, **tuning(), **common)
        elif args.command == "compare":
            ref_key = os.environ.get(args.ref_api_key_env) if args.ref_api_key_env else key
            reference = api.Endpoint(args.ref_base_url, args.ref_model or args.model, ref_key, args.concurrency, args.timeout, extra)
            report = await api.acompare(endpoint(args.base_url, args.model), reference, runs=args.runs, options=options(), **tuning(), **common)
        else:
            report = await api.arun(endpoint(args.base_url, args.model), options=options(), **common)
    except ValueError as e:
        sys.exit(str(e))

    (run_dir / "report.json").write_text(json.dumps(report.to_dict(), indent=1))
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(report.to_dict(), indent=1))
    print(render(report, args.verbose))
    if args.command == "baseline":
        print(f"Baseline written to {args.output}")
        return 2 if report.errors else 0
    if report.status == "inconclusive" and getattr(args, "strict", False):
        return 1
    return EXIT[report.status]


def main() -> None:
    args = _parser().parse_args()
    if args.command == "fake":
        from .fakeserver import FAULTS, FakeServer

        if args.fault not in FAULTS:
            sys.exit("faults:\n" + "\n".join(f"  {k:<18} {v}" for k, v in FAULTS.items()))
        server = FakeServer(args.fault, args.port)
        print(f"fake endpoint ({args.fault}) at {server.base_url}, model name: fake-model. Ctrl-C to stop.")
        try:
            server.httpd.serve_forever()
        except KeyboardInterrupt:
            pass
        return
    if args.command == "monitor":
        from .monitor_cli import run

        sys.exit(run(args))
    if args.command == "diagnose":
        from .diagnose import diagnose

        causes = diagnose(json.loads(Path(args.report).read_text()))
        for i, c in enumerate(causes, 1):
            print(f"{i}. {c['cause']} ({c['confidence']})")
            for e in c["evidence"]:
                print(f"     {e}")
            print(f"     Next: {c['next']}\n")
        if not causes:
            print("Nothing in this report needs explaining.")
        sys.exit(0)
    if args.command == "methods":
        for m in api.methods():
            print(f"{m['name']:<12} {m['title']}\n{'':<12} {m['description']}\n")
        return
    if args.command == "serve":
        from .server import Service

        token = os.environ.get(args.token_env)
        if not token and args.host not in ("127.0.0.1", "localhost", "::1"):
            sys.exit(f"refusing to listen on {args.host} without a token: set {args.token_env}")
        httpd = Service(args.data_dir, token, args.investigate_cmd).make_server(args.host, args.port)
        print(f"inferdrift UI and API at http://{args.host}:{args.port} ({'token required' if token else 'no token, localhost only'}). Ctrl-C to stop.")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
        return
    try:
        sys.exit(asyncio.run(_main(args)))
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    main()
