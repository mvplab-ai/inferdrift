"""Check 7: first-token log-probability tracking.

Asks for a single output token on very short prompts and records the
log-probabilities of the most likely candidates. Those numbers come straight
from the weights, so they move when the model is swapped, fine-tuned or
requantized, usually long before the visible text changes. It is the cheapest
check here: one token per request.

Follows the idea of "Log Probability Tracking of LLM APIs" (arXiv 2512.03816).
The paper uses a two-sample permutation test; this version instead asks, per
prompt, whether the shift exceeds the spread the baseline itself showed, so it
can feed the same sequential test as every other metric.

  shift      the candidates' log-probabilities stay within the baseline's own spread
  top_token  the most likely first token is unchanged
"""

from __future__ import annotations

import asyncio
from collections import Counter
from typing import Any

from ..client import Client, EndpointError
from .base import Check, Options, Outcome, Trial

TOP_K = 5
MIN_TOLERANCE = 0.02

_PROMPTS = [
    "The", "Hello", "Once upon a", "1 + 1 =", "The capital of France is", "def main(", "Roses are red,",
    "In conclusion,", "SELECT * FROM", "Dear Sir or", "The quick brown", "E = mc", "To be or not to",
    "Step 1:", "Yes or no:", "A, B, C,",
]
PROMPTS = {f"p{i:02d}": p for i, p in enumerate(_PROMPTS)}


def oracle() -> dict[str, Any]:
    return {p: "token" for p in PROMPTS.values()}


def _distance(sample: dict[str, float], mean: dict[str, float]) -> float | None:
    shared = [t for t in sample if t in mean]
    return sum(abs(sample[t] - mean[t]) for t in shared) / len(shared) if shared else None


class LogprobCheck(Check):
    name = "logprob"
    title = "Log-probability tracking"
    description = "One-token requests; catches swaps, fine-tunes and requantization from shifts in token probabilities. Cheapest check. Needs an endpoint that returns logprobs."

    async def collect(self, client: Client, opts: Options, round_no: int) -> Any:
        async def one(key: str):
            r = await client.chat(
                [{"role": "user", "content": PROMPTS[key]}], tag=f"logprob/{key}",
                temperature=0, seed=opts.seed, max_tokens=1, logprobs=True, top_logprobs=TOP_K,
            )
            return {t: round(lp, 5) for t, lp in (r.top[0] if r.top else {}).items()}

        keys = list(PROMPTS)
        try:
            first = await one(keys[0])
        except EndpointError as e:
            if 400 <= e.status < 500:
                return {"skipped": f"endpoint rejected a request for logprobs: {e}"}
            raise
        if not first:
            return {"skipped": "endpoint accepted the request but returned no logprobs"}
        rest = await asyncio.gather(*[one(k) for k in keys[1:]])
        return {"items": dict(zip(keys, [first, *rest]))}

    def build_reference(self, observations: list[Any]) -> Any:
        ref: dict[str, Any] = {}
        for key in PROMPTS:
            runs = [o["items"][key] for o in observations if o.get("items", {}).get(key)]
            if not runs:
                continue
            seen = Counter(t for r in runs for t in r)
            mean = {t: sum(r[t] for r in runs if t in r) / n for t, n in seen.items() if n * 2 >= len(runs)}
            spread = max((d for r in runs if (d := _distance(r, mean)) is not None), default=0.0)
            top = Counter(max(r, key=r.get) for r in runs).most_common(1)[0][0]
            ref[key] = {"mean": {t: round(v, 5) for t, v in mean.items()}, "tolerance": round(max(MIN_TOLERANCE, 3 * spread), 5), "top": top}
        return ref

    def score(self, obs: Any, reference: Any, opts: Options) -> Outcome:
        if "skipped" in obs:
            return Outcome(skipped=obs["skipped"])
        out = Outcome()
        for key, ref in (reference or {}).items():
            got = obs["items"].get(key)
            if not got:
                continue
            top = max(got, key=got.get)
            out.trials.append(Trial("top_token", key, top == ref["top"], "" if top == ref["top"] else f"baseline {ref['top']!r} now {top!r}"))
            d = _distance(got, ref["mean"])
            ok = d is not None and d <= ref["tolerance"]
            why = "" if ok else ("no candidate tokens in common with the baseline" if d is None else f"mean |logprob shift| {d:.3f} > tolerance {ref['tolerance']:.3f}")
            out.trials.append(Trial("shift", key, ok, why))
        return out
