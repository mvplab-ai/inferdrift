"""Check 4: long-output stress.

Long generations where every line has a known answer. Each task is split into
ten position buckets, so an endpoint that goes wrong only late in a long
generation (KV-cache or precision errors) shows up as failures in late buckets.
"""

from __future__ import annotations

import asyncio
import random
import re
from typing import Any

from ..client import Client
from .base import Check, Options, Outcome, Trial

BUCKETS = 10
_WORDS = (
    "amber anchor basil beacon cedar cobalt copper delta ember fable garnet harbor indigo jasper kettle lantern maple "
    "nectar olive pebble quartz raven saffron timber umber velvet walnut yarrow zephyr birch clover dune fennel glacier"
).split()


def _tasks() -> dict[str, dict[str, Any]]:
    rng = random.Random(7)
    words = [rng.choice(_WORDS) + rng.choice(_WORDS) for _ in range(100)]
    return {
        "multiples": {
            "prompt": "For every integer n from 1 to 300, write one line in the exact form 'n x 7 = result'. "
            "Write all 300 lines, with no other text and no skipped lines.",
            "expected": {n: str(n * 7) for n in range(1, 301)},
            "pattern": r"^\s*(\d+)\s*[x×*]\s*7\s*=\s*([\d,]+)\s*$",
        },
        "squares": {
            "prompt": "For every integer n from 1 to 200, write one line in the exact form 'n squared = result'. "
            "Write all 200 lines, with no other text and no skipped lines.",
            "expected": {n: str(n * n) for n in range(1, 201)},
            "pattern": r"^\s*(\d+)\s*squared\s*=\s*([\d,]+)\s*$",
        },
        "copy": {
            "prompt": "Below are 100 numbered words. Write them back, one per line, in the exact form 'n. WORD' with the "
            "word in upper case. Write all 100 lines and nothing else.\n\n"
            + "\n".join(f"{i}. {w}" for i, w in enumerate(words, 1)),
            "expected": {i: w.upper() for i, w in enumerate(words, 1)},
            "pattern": r"^\s*(\d+)\.\s*([A-Za-z]+)\s*$",
        },
    }


TASKS = _tasks()


def _render(task: dict[str, Any]) -> str:
    p = task["prompt"]
    if "x 7" in p:
        return "\n".join(f"{n} x 7 = {v}" for n, v in task["expected"].items())
    if "squared" in p:
        return "\n".join(f"{n} squared = {v}" for n, v in task["expected"].items())
    return "\n".join(f"{n}. {v}" for n, v in task["expected"].items())


def oracle() -> dict[str, Any]:
    return {t["prompt"]: _render(t) for t in TASKS.values()}


class LongOutputCheck(Check):
    name = "long_output"
    title = 'Long-output stress'
    description = 'Long generations where every line has a known answer, scored by position. Catches errors that only appear late in a generation.'

    async def collect(self, client: Client, opts: Options, round_no: int) -> Any:
        async def one(name: str):
            r = await client.chat(
                [{"role": "user", "content": TASKS[name]["prompt"]}],
                tag=f"long_output/{name}",
                temperature=0,
                seed=opts.seed,
                max_tokens=opts.long_max_tokens,
            )
            return {"text": r.text, "finish": r.finish_reason, "completion_tokens": r.completion_tokens}

        names = list(TASKS)
        return dict(zip(names, await asyncio.gather(*[one(n) for n in names])))

    def score(self, obs: Any, reference: Any, opts: Options) -> Outcome:
        out = Outcome()
        for name, task in TASKS.items():
            got = obs.get(name)
            if got is None:
                continue
            pattern = re.compile(task["pattern"], re.IGNORECASE)
            lines: dict[int, str] = {}
            for line in got["text"].splitlines():
                m = pattern.match(line)
                if m:
                    lines.setdefault(int(m.group(1)), m.group(2).replace(",", ""))
            keys = list(task["expected"])
            size = len(keys) // BUCKETS
            for b in range(BUCKETS):
                bucket = keys[b * size : (b + 1) * size]
                bad = [n for n in bucket if lines.get(n) != task["expected"][n]]
                detail = ""
                if bad:
                    n = bad[0]
                    detail = f"{len(bad)}/{len(bucket)} lines wrong, first: line {n} expected {task['expected'][n]} got {lines.get(n, 'nothing')}"
                out.trials.append(Trial("lines", f"{name}:{b}", not bad, detail))
            if got["finish"] == "length":
                out.notes.append(f"{name}: output hit the {opts.long_max_tokens}-token limit before finishing")
        return out
