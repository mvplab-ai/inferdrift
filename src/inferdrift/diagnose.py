"""Turn a failed report into the most likely causes, by fixed rules.

No model is involved. Each rule reads which metrics and gates failed and in what combination,
because the combination is what separates the causes:

    token probabilities moved, top token did not   -> same model, different weights or precision
    top token moved, or the server fingerprint did -> a different model
    only tool-call metrics moved                   -> the serving layer (template or parser)
    a parameter gate failed                        -> the endpoint ignores request parameters
    a context gate failed                          -> the context window or output is cut short

The result is a list, most likely cause first. An empty list means nothing was found to explain.
"""

from __future__ import annotations

import re
from typing import Any

BAD = ("degraded", "below_floor")


def diagnose(report: dict[str, Any]) -> list[dict[str, Any]]:
    metrics = {f"{m['check']}.{m['metric']}": m for m in report.get("metrics", [])}
    bad = lambda key: metrics.get(key, {}).get("status") in BAD
    bad_in = lambda check: [k for k in metrics if k.startswith(check + ".") and bad(k)]
    gates = [g for g in report.get("gates", []) if not g["passed"] and not g.get("failed_at_baseline")]
    gate = lambda check: [g for g in gates if g["check"] == check]
    notes = report.get("notes", [])
    ref = "the reference" if report.get("mode") == "compare" else "the baseline"

    def line(key: str) -> str:
        m = metrics[key]
        was = f", {m['expected_rate']:.1%} at {ref}" if m.get("expected_rate") is not None else ""
        return f"{key}: {m['rate']:.1%} now{was}"

    out: list[dict[str, Any]] = []
    add = lambda cause, confidence, evidence, nxt: out.append({"cause": cause, "confidence": confidence, "evidence": evidence, "next": nxt})

    # 1. The endpoint does not do what the request says. This comes first because it explains other
    #    differences: an ignored max_tokens or temperature changes every output.
    params = gate("params")
    if params:
        names = ", ".join(g["name"].removesuffix("_applied") for g in params)
        add(f"The endpoint ignores request parameters ({names})", "likely", [f"{g['name']}: {g['detail']}" for g in params],
            "Check for a proxy or router in front of the model that drops or overrides sampling parameters, and the server's own defaults.")

    contract = gate("contract")
    cut = [g for g in contract if g["name"] in ("needle_recalled", "prompt_not_truncated")]
    capped = [g for g in contract if g["name"] == "max_output_honored"]
    if cut:
        add("The context window is smaller than claimed, or prompts are being truncated", "likely", [f"{g['name']}: {g['detail']}" for g in cut],
            "Compare the server's configured context length with the advertised one, and look for a truncation setting in the gateway.")
    if capped:
        add("Output is cut short before the requested length", "likely", [f"{g['name']}: {g['detail']}" for g in capped],
            "Look for a lower max-output limit in the server or gateway configuration.")

    # 2. What is being served.
    served = next((n for n in notes if "response 'model' field changed" in n), None)
    renamed = bool(served and (m := re.search(r"now '([^']*)'", served)) and m.group(1) != report.get("model"))
    new_build = next((n for n in notes if "system_fingerprint changed" in n), None)
    fingerprint_moved = bad("fingerprint.text") or bad("fingerprint.logprob") or bad("logprob.shift")
    explained = bool(params or cut or capped)  # those faults change outputs on their own
    side_effect = ["This may be a side effect of the cause above, not a separate change."] if explained else []

    if fingerprint_moved and (bad("logprob.top_token") or new_build or renamed):
        evidence = [line(k) for k in ("logprob.top_token", "logprob.shift", "fingerprint.text") if k in metrics and bad(k)]
        evidence += [n for n in (new_build, served if renamed else None) if n]
        add("A different model is being served under the same name", "possible" if explained else "likely", evidence + side_effect,
            "Ask the provider what changed. Compare against a trusted endpoint with `inferdrift compare`.")
    elif fingerprint_moved:
        evidence = [line(k) for k in ("logprob.shift", "fingerprint.logprob", "fingerprint.text") if k in metrics and bad(k)]
        if "logprob.top_token" in metrics and not bad("logprob.top_token"):
            evidence.append(f"{line('logprob.top_token')}: the most likely token is mostly unchanged, so the model is the same family")
        tasks_hit = bad_in("capability") + bad_in("long_output")
        if tasks_hit:
            evidence += [line(k) for k in tasks_hit] + ["Task accuracy also dropped. That is consistent with heavier quantization (for example 4-bit), but the probability and text changes are the stronger evidence."]
        else:
            evidence.append("Task scores are unchanged, so a quality benchmark alone would not show this. That is typical of mild quantization (for example 8-bit).")
        if "logprob.shift" not in metrics and "fingerprint.logprob" not in metrics:
            evidence.append("The endpoint returns no logprobs, so a different model cannot be ruled out.")
        add("The same model is being served with different weights or precision (quantization, a different build, or a fine-tune)",
            "possible" if explained else "likely", evidence + side_effect,
            "Ask the provider which quantization is served. Compare against a full-precision endpoint with `inferdrift compare`.")

    # 3. The serving layer.
    tools = bad_in("tools")
    tools_rejected = [r for r in report.get("regressions", []) if r.startswith("tools")]
    if tools or tools_rejected:
        evidence = [line(k) for k in tools] + tools_rejected
        leaked = any("leaked into text" in f.get("detail", "") for k in tools for f in metrics[k].get("failures", []))
        if leaked:
            evidence.append("Tool calls are arriving as text in the message content, which is what a wrong chat template or parser produces.")
        if not fingerprint_moved:
            evidence.append("The model's own outputs are unchanged, so the serving layer changed, not the weights.")
        add("Tool-call handling changed (chat template or tool-call parser)", "possible" if fingerprint_moved else "likely", evidence,
            "Check for an inference-server upgrade or a changed chat template, tool-call parser or guided-decoding setting.")

    long_bad = bad_in("long_output")
    if long_bad and not fingerprint_moved and not capped:
        add("Long generations go wrong", "possible", [line(k) for k in long_bad],
            "Open the failing examples: failures only in the late position groups point to a cache or precision fault that grows with length.")

    cap_bad = bad_in("capability")
    if cap_bad and not fingerprint_moved and not out:
        add("Task accuracy dropped with no change in the model's fingerprint", "possible", [line(k) for k in cap_bad],
            "Look for a system prompt or default sampling setting added in front of the model.")

    other = [r for r in report.get("regressions", []) if not r.startswith("tools")]
    if other:
        add("The endpoint now rejects something it accepted before", "likely", other, "Check the provider's changelog for a removed feature.")
    if not out and report.get("errors"):
        add("The check could not complete", "likely", report["errors"][:3], "Confirm the endpoint is reachable and the API key is valid, then run the check again.")
    return out
