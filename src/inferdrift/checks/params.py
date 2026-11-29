"""Check 1: does the endpoint actually apply temperature, top_p, max_tokens and stop?"""

from __future__ import annotations

import asyncio
from typing import Any

from ..client import Client, EndpointError
from .base import Check, Gate, Options, Outcome

ESSAY = "Write a 300 word essay about rivers."
CREATIVE = "Invent a name for a new coffee shop and describe it in one sentence."
COUNT = "Count from 1 to 20, separated by commas. Output the numbers only."
SAMPLES = 5
MAX_TOKENS = 16


def oracle() -> dict[str, Any]:
    return {
        ESSAY: " ".join(["Rivers shape the land they cross."] * 50),
        COUNT: ", ".join(str(i) for i in range(1, 21)),
    }


class ParamsCheck(Check):
    name = "params"
    title = 'Parameter enforcement'
    description = 'Sends extreme temperature, top_p, max_tokens and stop values and confirms the output changes. Needs no baseline.'
    sampled = False

    async def collect(self, client: Client, opts: Options, round_no: int) -> Any:
        msg = lambda text: [{"role": "user", "content": text}]

        async def sample(tag: str, **params: Any) -> list[str] | str:
            try:
                replies = await asyncio.gather(
                    *[client.chat(msg(CREATIVE), tag=f"params/{tag}", max_tokens=48, **params) for _ in range(SAMPLES)]
                )
                return [r.output.strip() for r in replies]
            except EndpointError as e:
                return f"error: {e}"

        async def single(tag: str, text: str, **params: Any) -> dict[str, Any]:
            try:
                r = await client.chat(msg(text), tag=f"params/{tag}", **params)
                return {"text": r.output, "finish": r.finish_reason, "completion_tokens": r.completion_tokens}
            except EndpointError as e:
                return {"error": str(e)}

        low, high, nucleus, capped, stopped = await asyncio.gather(
            sample("temp-low", temperature=0),
            sample("temp-high", temperature=1.5),
            sample("top-p", temperature=1.5, top_p=0.01),
            single("max-tokens", ESSAY, max_tokens=MAX_TOKENS, temperature=0),
            single("stop", COUNT, max_tokens=120, temperature=0, stop=[" 8", "8,"]),
        )
        return {"low": low, "high": high, "nucleus": nucleus, "capped": capped, "stopped": stopped}

    def score(self, obs: Any, reference: Any, opts: Options) -> Outcome:
        out = Outcome()
        low, high, nucleus = obs["low"], obs["high"], obs["nucleus"]

        if isinstance(low, str) or isinstance(high, str):
            out.notes.append(f"temperature probe rejected: {low if isinstance(low, str) else high}")
        else:
            d_low, d_high = len(set(low)), len(set(high))
            out.gates.append(
                Gate(
                    "temperature_applied",
                    d_high > d_low and d_high >= 3,
                    f"{d_low}/{SAMPLES} distinct outputs at temperature 0, {d_high}/{SAMPLES} at 1.5",
                )
            )
            if isinstance(nucleus, str):
                out.notes.append(f"top_p probe rejected: {nucleus}")
            else:
                d_nuc = len(set(nucleus))
                out.gates.append(
                    Gate(
                        "top_p_applied",
                        d_nuc < d_high and d_nuc <= 2,
                        f"{d_nuc}/{SAMPLES} distinct outputs at temperature 1.5 with top_p 0.01, {d_high}/{SAMPLES} without",
                    )
                )

        capped = obs["capped"]
        if "error" in capped:
            out.notes.append(f"max_tokens probe rejected: {capped['error']}")
        else:
            used = capped["completion_tokens"]
            words = len(capped["text"].split())
            ok = words <= MAX_TOKENS * 2 and (used is None or used <= MAX_TOKENS)
            out.gates.append(
                Gate(
                    "max_tokens_applied",
                    ok,
                    f"asked for {MAX_TOKENS} tokens, got {used if used is not None else '?'} tokens / {words} words, "
                    f"finish_reason={capped['finish']}",
                )
            )

        stopped = obs["stopped"]
        if "error" in stopped:
            out.notes.append(f"stop probe rejected: {stopped['error']}")
        else:
            text = stopped["text"]
            out.gates.append(
                Gate("stop_applied", "9" not in text and "10" not in text, f"output with stop at 8: {text.strip()[:60]!r}")
            )
        return out
