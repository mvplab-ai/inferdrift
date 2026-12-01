"""Runs checks against an endpoint: build a baseline, compare against one, or run once."""

from __future__ import annotations

import asyncio
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Callable

from . import __version__
from .checks import PROBE_SET, Check, Options
from .client import Client
from .stats import Sprt, smoothed_rate

DEFAULT_FLOORS = {"tools.valid_json": 0.98, "tools.schema": 0.90}
Progress = Callable[[str], None]


@dataclass
class MetricRow:
    check: str
    metric: str
    status: str  # ok, degraded, inconclusive, info, below_floor
    passes: int
    trials: int
    expected_rate: float | None = None
    floor: float | None = None
    failures: list[dict[str, str]] = field(default_factory=list)

    @property
    def rate(self) -> float:
        return self.passes / self.trials if self.trials else float("nan")


@dataclass
class GateRow:
    check: str
    name: str
    passed: bool
    detail: str
    failed_at_baseline: bool = False


@dataclass
class Report:
    mode: str
    base_url: str
    model: str
    rounds: int = 0
    requests: int = 0
    seconds: float = 0.0
    evidence: str | None = None
    metrics: list[MetricRow] = field(default_factory=list)
    gates: list[GateRow] = field(default_factory=list)
    skipped: dict[str, str] = field(default_factory=dict)
    regressions: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        if any(m.status in ("degraded", "below_floor") for m in self.metrics) or self.regressions:
            return "fail"
        if any(not g.passed and not g.failed_at_baseline for g in self.gates):
            return "fail"
        if self.errors:
            return "error"
        if any(m.status == "inconclusive" for m in self.metrics):
            return "inconclusive"
        return "pass"

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["status"] = self.status
        for m, row in zip(d["metrics"], self.metrics):
            m["rate"] = row.rate if row.trials else None
        from .diagnose import diagnose

        d["diagnosis"] = diagnose(d) if self.mode != "baseline" else []
        return d


async def _collect(checks: list[Check], client: Client, opts: Options, round_no: int) -> dict[str, Any]:
    async def one(check: Check) -> Any:
        try:
            return await check.collect(client, opts, round_no)
        except Exception as e:  # one broken check must not hide the others
            return {"__error__": f"{type(e).__name__}: {e}"}

    return dict(zip([c.name for c in checks], await asyncio.gather(*[one(c) for c in checks])))


def _failed(obs: Any) -> str | None:
    return obs.get("__error__") if isinstance(obs, dict) else None


def _add_failures(row_failures: dict[str, str], trials: list[Any]) -> None:
    for t in trials:
        if not t.passed and t.item not in row_failures:
            row_failures[t.item] = t.detail


def _finish(report: Report, client: Client, started: float) -> None:
    report.requests, report.seconds = client.requests, time.time() - started
    if client.starved:
        report.notes.append(
            f"{client.starved} replies ran out of tokens while the model was still reasoning, so they had no answer. "
            'Turn reasoning off with extra_body (for example {"reasoning_effort": "none"}) or raise answer_max_tokens.'
        )


async def build_baseline(
    client: Client, checks: list[Check], opts: Options, runs: int, progress: Progress = lambda s: None
) -> tuple[dict[str, Any], Report]:
    started = time.time()
    report = Report("baseline", client.base_url, client.model)
    gate_checks = [c for c in checks if not c.sampled]
    sampled = [c for c in checks if c.sampled]
    out: dict[str, Any] = {}

    progress("running checks that need no baseline")
    gate_obs = await _collect(gate_checks, client, opts, 0)
    for c in gate_checks:
        if err := _failed(gate_obs[c.name]):
            report.errors.append(f"{c.name}: {err}")
            continue
        outcome = c.score(gate_obs[c.name], None, opts)
        out[c.name] = {"gates": {g.name: g.passed for g in outcome.gates}}
        report.gates += [GateRow(c.name, g.name, g.passed, g.detail) for g in outcome.gates]
        report.notes += [f"{c.name}: {n}" for n in outcome.notes]

    observations: dict[str, list[Any]] = {c.name: [] for c in sampled}
    for r in range(runs):
        progress(f"baseline run {r + 1}/{runs}")
        got = await _collect(sampled, client, opts, r)
        for c in sampled:
            if err := _failed(got[c.name]):
                report.errors.append(f"{c.name} run {r + 1}: {err}")
            else:
                observations[c.name].append(got[c.name])
    report.rounds = runs

    for c in sampled:
        obs_list = observations[c.name]
        if not obs_list:
            continue
        reference = c.build_reference(obs_list)
        rates: dict[str, dict[str, list[int]]] = {}
        failures: dict[str, dict[str, str]] = {}
        skipped = None
        notes: set[str] = set()
        for obs in obs_list:
            outcome = c.score(obs, reference, opts)
            skipped = skipped or outcome.skipped
            notes.update(outcome.notes)
            for t in outcome.trials:
                cell = rates.setdefault(t.metric, {}).setdefault(t.item, [0, 0])
                cell[0] += int(t.passed)
                cell[1] += 1
            for metric in {t.metric for t in outcome.trials}:
                _add_failures(failures.setdefault(metric, {}), [t for t in outcome.trials if t.metric == metric])
        out[c.name] = {"reference": reference, "rates": rates, "skipped": skipped}
        report.notes += [f"{c.name}: {n}" for n in sorted(notes)]
        if skipped:
            report.skipped[c.name] = skipped
        for metric, items in rates.items():
            row = MetricRow(c.name, metric, "info", sum(v[0] for v in items.values()), sum(v[1] for v in items.values()))
            row.failures = [{"item": k, "detail": v} for k, v in list(failures.get(metric, {}).items())[:5]]
            report.metrics.append(row)

    _finish(report, client, started)
    baseline = {
        "inferdrift": __version__,
        "probe_set": PROBE_SET,
        "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "base_url": client.base_url,
        "model": client.model,
        "runs": runs,
        "options": {k: v for k, v in asdict(opts).items() if k != "floors"},
        "checks": out,
    }
    return baseline, report


async def run_checks(
    client: Client,
    checks: list[Check],
    opts: Options,
    baseline: dict[str, Any] | None = None,
    max_rounds: int = 5,
    alpha: float = 0.01,
    beta: float = 0.05,
    delta: float = 0.10,
    progress: Progress = lambda s: None,
) -> Report:
    """Compare against a baseline, or with no baseline run one round and report rates."""
    started = time.time()
    report = Report("check" if baseline else "run", client.base_url, client.model)
    base = (baseline or {}).get("checks", {})
    floors = dict(opts.floors) if baseline else {**DEFAULT_FLOORS, **opts.floors}
    gate_checks = [c for c in checks if not c.sampled]
    sampled = [c for c in checks if c.sampled and (not baseline or c.name in base)]
    if baseline:
        report.notes += [f"{c.name}: not in the baseline, skipped" for c in checks if c.sampled and c.name not in base]

    progress("running checks that need no baseline")
    gate_obs = await _collect(gate_checks, client, opts, 0)
    for c in gate_checks:
        if err := _failed(gate_obs[c.name]):
            report.errors.append(f"{c.name}: {err}")
            continue
        outcome = c.score(gate_obs[c.name], None, opts)
        known = base.get(c.name, {}).get("gates", {})
        report.gates += [GateRow(c.name, g.name, g.passed, g.detail, known.get(g.name) is False) for g in outcome.gates]
        report.notes += [f"{c.name}: {n}" for n in outcome.notes]

    tests: dict[tuple[str, str], Sprt] = {}
    counts: dict[tuple[str, str], list[int]] = {}
    failures: dict[tuple[str, str], dict[str, str]] = {}
    recorded: dict[tuple[str, str], float] = {}  # sum of unsmoothed baseline rates, for display
    notes: set[str] = set()
    active = list(sampled)
    for r in range(max_rounds if baseline else 1):
        if not active:
            break
        progress(f"round {r + 1}" + (f"/{max_rounds}" if baseline else ""))
        got = await _collect(active, client, opts, r)
        report.rounds = r + 1
        for c in list(active):
            if err := _failed(got[c.name]):
                report.errors.append(f"{c.name} round {r + 1}: {err}")
                active.remove(c)
                continue
            outcome = c.score(got[c.name], base.get(c.name, {}).get("reference"), opts)
            notes.update(f"{c.name}: {n}" for n in outcome.notes)
            if outcome.skipped:
                if baseline and not base[c.name].get("skipped"):
                    report.regressions.append(f"{c.name}: worked at baseline, now: {outcome.skipped}")
                else:
                    report.skipped[c.name] = outcome.skipped
                active.remove(c)
                continue
            rates = base.get(c.name, {}).get("rates", {})
            for t in outcome.trials:
                key = (c.name, t.metric)
                if baseline:
                    cell = rates.get(t.metric, {}).get(t.item)
                    if cell is None:
                        continue  # the baseline never saw this item, so there is nothing to compare
                    test = tests.setdefault(key, Sprt(alpha, beta, delta))
                    if cell[0]:  # a probe that never passed at the baseline cannot get worse, so it is no evidence
                        test.add(t.passed, smoothed_rate(*cell))
                    recorded[key] = recorded.get(key, 0.0) + cell[0] / cell[1]
                cell_now = counts.setdefault(key, [0, 0])
                cell_now[0] += int(t.passed)
                cell_now[1] += 1
                if not t.passed:
                    failures.setdefault(key, {}).setdefault(t.item, t.detail)
        if baseline:
            for c in list(active):
                mine = [t for k, t in tests.items() if k[0] == c.name]
                if mine and all([t.decide() != "inconclusive" for t in mine]):
                    active.remove(c)

    report.notes += sorted(notes)
    for key, (passes, total) in counts.items():
        name = f"{key[0]}.{key[1]}"
        row = MetricRow(key[0], key[1], "info", passes, total, floor=floors.get(name))
        if baseline:
            row.status, row.expected_rate = tests[key].decide(), recorded[key] / total
        if row.floor is not None and row.rate < row.floor:
            row.status = "below_floor"
        row.failures = [{"item": k, "detail": v} for k, v in list(failures.get(key, {}).items())[:5]]
        report.metrics.append(row)
    _finish(report, client, started)
    return report
