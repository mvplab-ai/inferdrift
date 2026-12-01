"""Plain-text rendering of a report."""

from __future__ import annotations

from .runner import Report

MARK = {"ok": "ok", "degraded": "DEGRADED", "inconclusive": "unsure", "info": "", "below_floor": "BELOW FLOOR"}


def render(report: Report, verbose: bool = False) -> str:
    lines = [f"inferdrift {report.mode}: {report.model} at {report.base_url}", ""]
    ref = "reference" if report.mode == "compare" else "baseline"
    if report.gates:
        lines.append("Checks that need no baseline")
        for g in report.gates:
            mark = "pass" if g.passed else (f"fail (also fails on the {ref})" if g.failed_at_baseline else "FAIL")
            lines.append(f"  {g.check + '.' + g.name:<34} {mark:<6} {g.detail}")
        lines.append("")
    if report.metrics:
        compared = report.mode in ("check", "compare")
        lines.append("Pass rates" + (f" against the {ref}" if compared else ""))
        lines.append(f"  {'metric':<24} {'now':>8} {ref:>9} {'trials':>7}  verdict" if compared else f"  {'metric':<24} {'rate':>8} {'trials':>7}")
        for m in report.metrics:
            name = f"{m.check}.{m.metric}"
            if compared:
                exp = f"{m.expected_rate:.1%}" if m.expected_rate is not None else "-"
                lines.append(f"  {name:<24} {m.rate:>8.1%} {exp:>9} {m.trials:>7}  {MARK[m.status]}")
            else:
                note = f"  BELOW FLOOR {m.floor:.0%}" if m.status == "below_floor" else ""
                lines.append(f"  {name:<24} {m.rate:>8.1%} {m.trials:>7}{note}")
            if m.failures and (verbose or m.status in ("degraded", "below_floor")):
                for f in m.failures[: None if verbose else 3]:
                    lines.append(f"      {f['item']}: {f['detail']}")
        lines.append("")
    causes = report.to_dict()["diagnosis"]
    if causes:
        lines.append("Likely cause")
        for i, c in enumerate(causes, 1):
            lines.append(f"  {i}. {c['cause']} ({c['confidence']})")
            lines += [f"       {e}" for e in c["evidence"][:4]]
            lines.append(f"       Next: {c['next']}")
        lines.append("")
    for title, entries in (
        ("Regressions", report.regressions),
        ("Skipped", [f"{k}: {v}" for k, v in report.skipped.items()]),
        ("Notes", report.notes),
        ("Errors", report.errors),
    ):
        if entries:
            lines.append(title)
            lines += [f"  {e}" for e in dict.fromkeys(entries)]
            lines.append("")
    lines.append(f"{report.requests} requests, {report.rounds} round(s), {report.seconds:.0f}s")
    if report.evidence:
        lines.append(f"Raw prompts and responses: {report.evidence}")
    if report.mode != "baseline":
        lines.append(f"Result: {report.status.upper()}")
    return "\n".join(lines)
