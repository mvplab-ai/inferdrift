"""Python API. The CLI and the HTTP server are thin layers over these functions.

    import inferdrift

    target = inferdrift.Endpoint("http://localhost:8000/v1", "my-model")
    data, _ = inferdrift.baseline(target, runs=20)      # 1. saved baseline
    report = inferdrift.check(data)                      #    ...compare later
    report = inferdrift.compare(target, reference)       # 2. live reference endpoint
    report = inferdrift.run(target)                      # 3. no reference

Each function has an async twin with an `a` prefix (abaseline, acheck, ...).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from .checks import ALL, BY_NAME, PROBE_SET, Check, Options
from .client import Client
from .runner import Progress, Report, build_baseline, run_checks

_quiet: Progress = lambda s: None


@dataclass
class Endpoint:
    base_url: str
    model: str
    api_key: str | None = None
    concurrency: int = 8
    timeout: float = 300.0
    extra_body: dict[str, Any] | None = None  # merged into every request, e.g. {"reasoning_effort": "none"}


def methods() -> list[dict[str, Any]]:
    """The checks that can be selected, in the order they run."""
    return [{"name": c.name, "title": c.title, "description": c.description, "needs_baseline": c.sampled} for c in ALL]


def select_checks(names: list[str] | None) -> list[Check]:
    if not names or names == ["all"]:
        return list(ALL)
    unknown = [n for n in names if n not in BY_NAME]
    if unknown:
        raise ValueError(f"unknown check(s): {', '.join(unknown)}. Available: {', '.join(BY_NAME)}")
    return [BY_NAME[n] for n in names]


def _client(e: Endpoint, evidence_dir: str | Path | None, filename: str) -> tuple[Client, str | None]:
    path = None
    if evidence_dir:
        Path(evidence_dir).mkdir(parents=True, exist_ok=True)
        path = Path(evidence_dir) / filename
    return Client(e.base_url, e.model, e.api_key, e.concurrency, e.timeout, path, extra_body=e.extra_body), str(path) if path else None


async def abaseline(
    endpoint: Endpoint,
    *,
    runs: int = 20,
    checks: list[str] | None = None,
    options: Options | None = None,
    evidence_dir: str | Path | None = None,
    progress: Progress = _quiet,
) -> tuple[dict[str, Any], Report]:
    """Record how an endpoint behaves. Returns (baseline data to save as JSON, report)."""
    client, evidence = _client(endpoint, evidence_dir, "requests.jsonl")
    try:
        data, report = await build_baseline(client, select_checks(checks), options or Options(), runs, progress)
    finally:
        await client.close()
    data["extra_body"] = endpoint.extra_body or {}
    report.evidence = evidence
    return data, report


async def acheck(
    baseline: dict[str, Any],
    endpoint: Endpoint | None = None,
    *,
    checks: list[str] | None = None,
    max_rounds: int = 5,
    alpha: float = 0.01,
    beta: float = 0.05,
    delta: float = 0.10,
    floors: dict[str, float] | None = None,
    evidence_dir: str | Path | None = None,
    progress: Progress = _quiet,
) -> Report:
    """Compare an endpoint with a baseline. Defaults to the endpoint the baseline was recorded from
    (pass `endpoint` to supply its API key or to test a different deployment)."""
    if baseline.get("probe_set") != PROBE_SET:
        raise ValueError(f"baseline uses probe set {baseline.get('probe_set')}, this version uses {PROBE_SET}; record a new baseline")
    endpoint = endpoint or Endpoint(baseline["base_url"], baseline["model"])
    if endpoint.extra_body is None:  # call the endpoint the way the baseline did
        endpoint = replace(endpoint, extra_body=baseline.get("extra_body") or None)
    opts = Options(**baseline["options"], floors=floors or {})
    client, evidence = _client(endpoint, evidence_dir, "requests.jsonl")
    try:
        report = await run_checks(client, select_checks(checks), opts, baseline, max_rounds, alpha, beta, delta, progress)
    finally:
        await client.close()
    report.evidence = evidence
    return report


async def arun(
    endpoint: Endpoint,
    *,
    checks: list[str] | None = None,
    options: Options | None = None,
    evidence_dir: str | Path | None = None,
    progress: Progress = _quiet,
) -> Report:
    """Run every check once with no reference: parameter and contract checks plus absolute pass rates."""
    client, evidence = _client(endpoint, evidence_dir, "requests.jsonl")
    try:
        report = await run_checks(client, select_checks(checks), options or Options(), None, progress=progress)
    finally:
        await client.close()
    report.evidence = evidence
    return report


async def acompare(
    endpoint: Endpoint,
    reference: Endpoint,
    *,
    runs: int = 5,
    checks: list[str] | None = None,
    options: Options | None = None,
    max_rounds: int = 5,
    alpha: float = 0.01,
    beta: float = 0.05,
    delta: float = 0.10,
    floors: dict[str, float] | None = None,
    evidence_dir: str | Path | None = None,
    progress: Progress = _quiet,
) -> Report:
    """Compare an endpoint with a live reference endpoint serving what it should be serving
    (for example the full-precision model). Nothing is saved."""
    ref_client, _ = _client(reference, evidence_dir, "reference-requests.jsonl")
    try:
        data, ref_report = await build_baseline(
            ref_client, select_checks(checks), options or Options(), runs, lambda s: progress(f"reference: {s}")
        )
    finally:
        await ref_client.close()
    report = await acheck(
        data, endpoint, checks=checks, max_rounds=max_rounds, alpha=alpha, beta=beta, delta=delta,
        floors=floors, evidence_dir=evidence_dir, progress=lambda s: progress(f"target: {s}"),
    )
    report.mode = "compare"
    report.requests += ref_report.requests
    report.seconds += ref_report.seconds
    report.errors = [f"reference: {e}" for e in ref_report.errors] + report.errors
    return report


def baseline(endpoint: Endpoint, **kwargs: Any) -> tuple[dict[str, Any], Report]:
    return asyncio.run(abaseline(endpoint, **kwargs))


def check(baseline: dict[str, Any], endpoint: Endpoint | None = None, **kwargs: Any) -> Report:
    return asyncio.run(acheck(baseline, endpoint, **kwargs))


def run(endpoint: Endpoint, **kwargs: Any) -> Report:
    return asyncio.run(arun(endpoint, **kwargs))


def compare(endpoint: Endpoint, reference: Endpoint, **kwargs: Any) -> Report:
    return asyncio.run(acompare(endpoint, reference, **kwargs))
