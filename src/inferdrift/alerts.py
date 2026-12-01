"""Webhook alerts for monitors. The payload has a `text` field, so a Slack
incoming-webhook URL works as is; other receivers get the structured fields too."""

from __future__ import annotations

import json
import urllib.request
from typing import Any


def transition(previous: str | None, now: str) -> str | None:
    """Alert only when the state changes, and never on an uncertain or errored check."""
    if now == "fail" and previous != "fail":
        return "degraded"
    if now == "pass" and previous == "fail":
        return "recovered"
    return None


def failing(report: dict[str, Any]) -> list[str]:
    bad = [f"{m['check']}.{m['metric']}" for m in report.get("metrics", []) if m["status"] in ("degraded", "below_floor")]
    bad += [f"{g['check']}.{g['name']}" for g in report.get("gates", []) if not g["passed"] and not g["failed_at_baseline"]]
    return bad + [r.split(":")[0] for r in report.get("regressions", [])]


def message(event: str, name: str, model: str, base_url: str, bad: list[str], cause: str | None = None) -> str:
    if event == "recovered":
        return f"inferdrift: {name} is back to its baseline ({model} at {base_url})."
    likely = f" Likely cause: {cause}." if cause else ""
    return f"inferdrift: {name} got worse ({model} at {base_url}).{likely} Failing: {', '.join(bad) or 'see report'}."


def send(url: str, text: str, **fields: Any) -> str | None:
    """POST the alert. Returns an error message, or None when it was delivered."""
    try:
        req = urllib.request.Request(
            url, data=json.dumps({"text": text, **fields}).encode(), headers={"Content-Type": "application/json"}, method="POST"
        )
        with urllib.request.urlopen(req, timeout=10):
            return None
    except Exception as e:
        return f"{type(e).__name__}: {e}"
