"""Check 6: contract checks.

  needle_recalled       facts placed at 10%, 50% and 90% of the claimed context window are
                        all still readable (truncation can drop either end or the middle)
  prompt_not_truncated  the endpoint reports about as many prompt tokens as were sent
  max_output_honored    a generation runs all the way to the requested max_tokens
"""

from __future__ import annotations

from typing import Any

from ..client import Client, EndpointError
from .base import Check, Gate, Options, Outcome

NEEDLES = {0.10: "7391-KESTREL", 0.50: "2048-HERON", 0.90: "5516-OSPREY"}  # depth in the window -> code
QUESTION = "The log above mentions three vault access codes. Reply with the three codes only, separated by commas."
COUNT_PROMPT = "Write the integers from 1 upward, one per line. Keep going and never stop."
CALIBRATION_LINES = 200
FILL = 0.93
WINDOW_KEYS = ("max_model_len", "context_length", "context_window", "max_context_length")


def _line(i: int) -> str:
    return f"Log entry {i}: sensor {i * 37 % 1000} reported status nominal at checkpoint {i * 91 % 10000}."


def _needle(code: str) -> str:
    return f"IMPORTANT: a vault access code is {code}."


def oracle() -> dict[str, Any]:
    return {COUNT_PROMPT: "\n".join(str(i) for i in range(1, 60001))}


class ContractCheck(Check):
    name = "contract"
    title = 'Contract checks'
    description = 'Facts placed at 10%, 50% and 90% of the claimed context window, and a generation run to the output limit. Needs no baseline.'
    sampled = False

    async def collect(self, client: Client, opts: Options, round_no: int) -> Any:
        obs: dict[str, Any] = {}
        window = opts.context_window
        if window is None:
            for m in await client.models():
                if m.get("id") == client.model:
                    window = next((int(m[k]) for k in WINDOW_KEYS if m.get(k)), None)
        obs["window"] = window

        if window:
            try:
                sample = "\n".join(_line(i) for i in range(CALIBRATION_LINES))
                cal = await client.chat([{"role": "user", "content": sample}], tag="contract/calibrate", max_tokens=1, temperature=0)
                per_line = (cal.prompt_tokens or len(sample) / 3.5) / CALIBRATION_LINES
                total = int(window * FILL / per_line)
                lines = [_line(i) for i in range(total)]
                for depth, code in sorted(NEEDLES.items(), reverse=True):
                    lines.insert(int(window * depth / per_line), _needle(code))
                r = await client.chat(
                    [{"role": "user", "content": "\n".join(lines) + "\n\n" + QUESTION}],
                    tag="contract/needle", max_tokens=64, temperature=0,
                )
                obs["needle"] = {"answer": r.text, "prompt_tokens": r.prompt_tokens, "sent_tokens": int(total * per_line)}
            except EndpointError as e:
                obs["needle"] = {"error": str(e)}

        try:
            r = await client.chat(
                [{"role": "user", "content": COUNT_PROMPT}], tag="contract/max-output", max_tokens=opts.max_output, temperature=0
            )
            obs["output"] = {"finish": r.finish_reason, "completion_tokens": r.completion_tokens, "lines": len(r.text.splitlines())}
        except EndpointError as e:
            obs["output"] = {"error": str(e)}
        return obs

    def score(self, obs: Any, reference: Any, opts: Options) -> Outcome:
        out = Outcome()
        window, needle = obs.get("window"), obs.get("needle")
        if not window:
            out.notes.append("context window unknown: pass --context-window to test it (the endpoint's /models did not report one)")
        elif "error" in needle:
            out.gates.append(Gate("needle_recalled", False, f"a prompt filling {FILL:.0%} of the claimed {window}-token window was rejected: {needle['error'][:200]}"))
        else:
            lost = [f"{d:.0%}" for d, code in NEEDLES.items() if code not in needle["answer"]]
            detail = f"lost the fact at {', '.join(lost)} of the {window}-token window" if lost else f"recalled facts at 10%, 50% and 90% of {window} tokens"
            out.gates.append(Gate("needle_recalled", not lost, f"{detail}; answer: {needle['answer'].strip()[:70]!r}"))
            if needle["prompt_tokens"] is not None:
                ok = needle["prompt_tokens"] >= 0.85 * needle["sent_tokens"]
                out.gates.append(Gate("prompt_not_truncated", ok, f"sent about {needle['sent_tokens']} tokens, endpoint counted {needle['prompt_tokens']}"))

        output = obs["output"]
        if "error" in output:
            out.gates.append(Gate("max_output_honored", False, f"request for {opts.max_output} output tokens was rejected: {output['error'][:200]}"))
        else:
            used = output["completion_tokens"]
            ok = output["finish"] == "length" and (used is None or 0.9 * opts.max_output <= used <= opts.max_output)
            out.gates.append(Gate("max_output_honored", ok, f"asked for {opts.max_output} tokens, got {used if used is not None else '?'} (finish_reason={output['finish']}, {output['lines']} lines)"))
        return out
