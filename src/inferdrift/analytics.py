"""Figures derived from a monitor's check history: how often it matched its
baseline, its incidents, and how each test has moved. Used by the HTTP API
(the `stats` field of a monitor) and by `inferdrift monitor`."""

from __future__ import annotations

import time
from typing import Any

NAMES = {
    "tools.trigger": "Calls a tool when it should", "tools.valid_json": "Tool arguments are valid JSON",
    "tools.schema": "Tool arguments match the schema", "tools.args": "Tool arguments have the right values",
    "logprob.top_token": "Most likely first word", "logprob.shift": "Word probabilities",
    "fingerprint.text": "Same answer to the same prompt", "fingerprint.logprob": "Word probabilities across an answer",
    "long_output.lines": "Long answers stay correct", "capability.math": "Arithmetic",
    "capability.extract": "Pulling facts into JSON", "capability.code": "Code that passes tests",
    "params.temperature_applied": "Temperature setting is applied", "params.top_p_applied": "Top-p setting is applied",
    "params.max_tokens_applied": "Output limit is applied", "params.stop_applied": "Stop sequences are applied",
    "contract.needle_recalled": "Reads the whole context window", "contract.prompt_not_truncated": "Prompt is not cut short",
    "contract.max_output_honored": "Writes up to the output limit",
}


def nice(key: str) -> str:
    return NAMES.get(key, key.replace(".", " ").replace("_", " "))


def state(mon: dict[str, Any]) -> str:
    """One plain-language word for where a monitor stands."""
    if mon["phase"] == "baselining":
        return "Learning the baseline"
    if mon["phase"] == "needs_key":
        return "Needs its API key"
    if mon["phase"] == "baseline_failed":
        return "Could not learn the baseline"
    if mon["paused"]:
        return "Paused"
    return {"fail": "Got worse", "pass": "Healthy", "error": "Could not run the check", "inconclusive": "Not sure yet"}.get(
        mon["status"], "Waiting for the first check"
    )


def incidents(mon: dict[str, Any]) -> list[dict[str, Any]]:
    """An incident is an unbroken run of failed checks; a passing check ends it."""
    out: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    for e in mon["history"]:
        if e["status"] == "fail":
            if cur is None:
                cur = {"start": e["ts"], "job_id": e["job_id"], "failing": [], "checks": 0, "open": True}
                out.append(cur)
            cur["failing"] += [f for f in e["failing"] if f not in cur["failing"]]
            cur["end"] = e["ts"]
            cur["checks"] += 1
        elif e["status"] == "pass" and cur is not None:
            cur.update(end=e["ts"], open=False)
            cur = None
    now = time.time()
    for i in out:
        i["seconds"] = (now if i["open"] else i["end"]) - i["start"]
    return out


def stats(mon: dict[str, Any], window: int = 40) -> dict[str, Any]:
    history = mon["history"]
    decided = [e for e in history if e["status"] in ("pass", "fail")]
    found = incidents(mon)
    breaks: dict[str, int] = {}
    for e in history:
        for f in e["failing"]:
            breaks[f] = breaks.get(f, 0) + 1
    worst = max(breaks.items(), key=lambda kv: kv[1], default=None)
    since = None
    for e in reversed(history):  # start of the current unbroken state
        if e["status"] != history[-1]["status"]:
            break
        since = e["ts"]
    tests: dict[str, Any] = {}
    recent = history[-window:]
    for name in (history[-1]["rates"] if history else {}):
        series = [e["rates"].get(name) for e in recent]
        seen = [v for v in series if v is not None]
        tests[name] = {"latest": series[-1], "lowest": min(seen) if seen else None, "series": series}
    return {
        "state": state(mon),
        "checks": len(history),
        "healthy": sum(e["status"] == "pass" for e in decided) / len(decided) if decided else None,
        "incidents": found,
        "longest_incident_seconds": max((i["seconds"] for i in found), default=0),
        "breaks_most": {"test": worst[0], "checks": worst[1]} if worst else None,
        "in_current_state_since": since,
        "tests": tests,
    }
