"""Check 3: output fingerprint.

Fixed prompts at temperature 0 with a fixed seed. The baseline records the
most common output per prompt and the log-probabilities of its tokens. A
different model, or the same weights at a different precision, shifts both.

  text     the output is identical to the baseline output
  logprob  the output is identical and its token log-probabilities stay within
           the spread the baseline itself showed
"""

from __future__ import annotations

import asyncio
from collections import Counter
from typing import Any

from ..client import Client, EndpointError
from .base import Check, Options, Outcome, Trial

MAX_TOKENS = 24
MIN_TOLERANCE = 0.05  # mean absolute log-probability difference per token

_PROMPTS = [
    "Continue this sentence with ten more words: The lighthouse keeper opened the door and",
    "Continue this sentence with ten more words: Nobody expected the old bridge to",
    "Continue this sentence with ten more words: In the middle of the exam, the lights",
    "Continue this sentence with ten more words: Her grandmother's recipe called for",
    "Name five uncommon fruits, separated by commas.",
    "Name five rivers in Asia, separated by commas.",
    "List four adjectives that describe fog.",
    "List six prime numbers greater than 50.",
    "Write one sentence about a fox that uses the word 'ledger'.",
    "Write one sentence about the sea that uses the word 'calculus'.",
    "Write a short Python expression that reverses a list called xs.",
    "Write a one-line SQL query that counts rows in a table named orders.",
    "Write a regular expression that matches a US ZIP code.",
    "Give a one-line shell command that lists hidden files.",
    "Describe the colour teal to someone who has never seen it, in one sentence.",
    "Describe the smell of rain in one sentence.",
    "Give a title for a novel about a clockmaker.",
    "Give a title for a documentary about bees.",
    "Suggest a name for a black cat and say why in a few words.",
    "Suggest a name for a sailing boat and say why in a few words.",
    "Rewrite more formally: 'gonna be late, traffic is nuts'.",
    "Rewrite more casually: 'I regret to inform you that the meeting is cancelled.'",
    "Translate into French: 'The keys are under the blue chair.'",
    "Translate into Spanish: 'We will leave before the sun rises.'",
    "What comes next in the sequence 2, 6, 12, 20, 30? Explain briefly.",
    "What is the opposite of 'reluctant'? Give three options.",
    "Finish the proverb and explain it briefly: A stitch in time",
    "Finish the proverb and explain it briefly: Still waters",
    "Explain what a mutex is in one sentence.",
    "Explain what inflation is in one sentence.",
    "Give one argument for and one against remote work, briefly.",
    "Give a metaphor for memory.",
]
PROMPTS = {f"f{i:02d}": p for i, p in enumerate(_PROMPTS)}


def oracle() -> dict[str, Any]:
    return {p: f"Reference answer {key} " + " ".join(p.split()[-6:]) for key, p in PROMPTS.items()}


def _distance(a: list[float], b: list[float]) -> float:
    n = min(len(a), len(b))
    return sum(abs(x - y) for x, y in zip(a[:n], b[:n])) / n if n else 0.0


class FingerprintCheck(Check):
    name = "fingerprint"
    title = 'Output fingerprint'
    description = 'Fixed prompts at temperature 0; compares the text and its token log-probabilities with the baseline. Catches model swaps and requantization.'

    async def collect(self, client: Client, opts: Options, round_no: int) -> Any:
        async def one(key: str, with_logprobs: bool):
            params: dict[str, Any] = {"temperature": 0, "seed": opts.seed, "max_tokens": MAX_TOKENS}
            if with_logprobs:
                params["logprobs"] = True
            return await client.chat([{"role": "user", "content": PROMPTS[key]}], tag=f"fingerprint/{key}", **params)

        keys = list(PROMPTS)
        with_logprobs = True
        try:
            first = await one(keys[0], True)
        except EndpointError as e:
            if not 400 <= e.status < 500:
                raise
            with_logprobs = False
            first = await one(keys[0], False)
        rest = await asyncio.gather(*[one(k, with_logprobs) for k in keys[1:]])
        replies = dict(zip(keys, [first, *rest]))
        return {
            "served_model": first.served_model,
            "system_fingerprint": first.system_fingerprint,
            "items": {k: {"text": r.output, "lps": [round(x, 5) for x in r.logprobs]} for k, r in replies.items()},
        }

    def build_reference(self, observations: list[Any]) -> Any:
        ref: dict[str, Any] = {"items": {}}
        ref["served_models"] = sorted({o["served_model"] for o in observations if o.get("served_model")})
        ref["system_fingerprints"] = sorted({o["system_fingerprint"] for o in observations if o.get("system_fingerprint")})
        for key in PROMPTS:
            runs = [o["items"][key] for o in observations if key in o.get("items", {})]
            if not runs:
                continue
            modal = Counter(r["text"] for r in runs).most_common(1)[0][0]
            same = [r for r in runs if r["text"] == modal]
            lps = same[0]["lps"]
            spread = max((_distance(r["lps"], lps) for r in same), default=0.0)
            ref["items"][key] = {"text": modal, "lps": lps, "tolerance": round(max(MIN_TOLERANCE, 3 * spread), 5)}
        return ref

    def score(self, obs: Any, reference: Any, opts: Options) -> Outcome:
        out = Outcome()
        if not reference:
            return out  # nothing to compare against without a baseline
        for key, ref in reference["items"].items():
            got = obs["items"].get(key)
            if got is None:
                continue
            same = got["text"] == ref["text"]
            out.trials.append(Trial("text", key, same, "" if same else f"baseline {ref['text']!r:.70} now {got['text']!r:.70}"))
            if same and ref["lps"] and got["lps"]:
                d = _distance(got["lps"], ref["lps"])
                out.trials.append(
                    Trial("logprob", key, d <= ref["tolerance"], f"mean |logprob shift| {d:.3f} > tolerance {ref['tolerance']:.3f}" if d > ref["tolerance"] else "")
                )
        model, known = obs.get("served_model"), reference.get("served_models") or []
        if model and known and model not in known:
            out.notes.append(f"response 'model' field changed: baseline {known}, now {model!r}")
        fp, known_fp = obs.get("system_fingerprint"), reference.get("system_fingerprints") or []
        if fp and known_fp and fp not in known_fp:
            out.notes.append(f"system_fingerprint changed: baseline {known_fp}, now {fp!r}")
        return out
