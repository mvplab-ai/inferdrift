"""A fake OpenAI-compatible endpoint that answers inferdrift's probes correctly,
and can be told to misbehave in the ways the checks are meant to catch.

Used by the test suite and by `inferdrift fake` for trying the tool without a model.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from .checks import capability, contract, fingerprint, logprob, longout, params, tools

FAULTS = {
    "healthy": "answers every probe correctly",
    "quantized": "small logprob shifts, some changed outputs, arithmetic and late-output errors",
    "swap": "a different model behind the same name",
    "broken-tools": "malformed tool-call JSON and tool calls leaking into text",
    "ignore-params": "temperature, top_p, max_tokens and stop are ignored",
    "truncate-context": "silently drops the middle of long prompts and caps output",
}
WORDS = "river stone cloud ember quiet silver garden window paper thunder orbit meadow lantern harbor velvet".split()
CONTEXT_WINDOW = 8000


def _oracle() -> dict[str, Any]:
    table: dict[str, Any] = {}
    for mod in (params, tools, fingerprint, logprob, longout, capability, contract):
        table.update(mod.oracle())
    return table


ORACLE = _oracle()
TOKEN = re.compile(r"\S+\s*")


def _h(*parts: Any) -> int:
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:12], 16)


def _answer(body: dict[str, Any], fault: str, rng: random.Random) -> dict[str, Any]:
    prompt = body["messages"][-1]["content"]
    prompt_tokens = len(TOKEN.findall(prompt))
    temperature = 0.0 if fault == "ignore-params" else float(body.get("temperature", 1.0))
    top_p = 1.0 if fault == "ignore-params" else float(body.get("top_p", 1.0))
    sampling = temperature > 0.3 and top_p > 0.1
    seen = prompt
    if fault == "truncate-context" and prompt_tokens > 2000:
        toks = TOKEN.findall(prompt)
        seen = "".join(toks[:800] + toks[-800:])
        prompt_tokens = 1600

    known = ORACLE.get(prompt)
    tool_call = None
    needles = re.findall(r"vault access code is (\S+?)\.", seen)
    if isinstance(known, dict) and body.get("tools"):
        args = json.dumps(known["arguments"])
        roll = rng.random()
        if fault == "broken-tools" and roll < 0.25:
            args = args[: len(args) // 2]
        if fault == "broken-tools" and 0.25 <= roll < 0.50:
            text = f'<tool_call>{{"name": "{known["tool"]}", "arguments": {args}}}</tool_call>'
        else:
            tool_call, text = {"name": known["tool"], "arguments": args}, ""
        if fault == "quantized" and rng.random() < 0.12 and tool_call:
            tool_call["arguments"] = json.dumps({**known["arguments"], "extra": None})
    elif isinstance(known, str):
        text = known
        if fault == "swap" and prompt in fingerprint.PROMPTS.values():
            text = "Different model. " + text
        if fault == "quantized":
            text = _quantize(prompt, text, rng)
    elif contract.QUESTION in prompt:
        text = ", ".join(needles) if needles else "I could not find an access code in the log."
    elif sampling:
        text = " ".join(rng.choice(WORDS) for _ in range(12))
    else:
        text = " ".join(WORDS[_h(prompt, i) % len(WORDS)] for i in range(12))

    finish = "tool_calls" if tool_call else "stop"
    if fault != "ignore-params":
        for stop in body.get("stop") or []:
            if stop in text:
                text = text[: text.index(stop)]
    toks = TOKEN.findall(text)
    limit = int(body.get("max_tokens") or 4096)
    if fault == "truncate-context":
        limit = min(limit, 100)
    if fault != "ignore-params" and len(toks) > limit:
        toks, finish = toks[:limit], "length"
    text = "".join(toks)

    message: dict[str, Any] = {"role": "assistant", "content": text or None}
    if tool_call:
        message["tool_calls"] = [{"id": f"call_{_h(prompt) % 10**8}", "type": "function", "function": tool_call}]
    choice: dict[str, Any] = {"index": 0, "message": message, "finish_reason": finish}
    if body.get("logprobs"):
        shift = {"quantized": 0.25, "swap": 0.6}.get(fault, 0.004)
        k = int(body.get("top_logprobs") or 0)
        lp = lambda i, j: -(_h(prompt, i, j) % 1000) / 2000 - j + rng.uniform(-shift, shift)
        alt = lambda i, j: {"token": f"alt{(j + (2 if fault == 'swap' else 0)) % 7}", "logprob": lp(i, j)}
        choice["logprobs"] = {
            "content": [
                {"token": t, "logprob": (own := lp(i, 0)), "top_logprobs": [{"token": t, "logprob": own}] + [alt(i, j) for j in range(1, k)]}
                for i, t in enumerate(toks)
            ]
        }
    return {
        "id": "chatcmpl-fake",
        "object": "chat.completion",
        "model": body.get("model"),
        "system_fingerprint": "fp_fake_v2" if fault == "swap" else "fp_fake_v1",
        "choices": [choice],
        "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": len(toks), "total_tokens": prompt_tokens + len(toks)},
    }


def _quantize(prompt: str, text: str, rng: random.Random) -> str:
    """Damage that looks like a lossy copy of the same model."""
    if prompt in fingerprint.PROMPTS.values():
        return text + " indeed" if _h(prompt) % 10 < 4 else text
    lines = text.split("\n")
    if len(lines) > 50:  # long outputs go wrong in the second half
        for i in range(len(lines) // 2, len(lines)):
            if rng.random() < 0.04:
                lines[i] = re.sub(r"\d(?=\D*$)", lambda m: str((int(m.group()) + 1) % 10), lines[i], count=1)
        return "\n".join(lines)
    if "Answer:" in text and rng.random() < 0.3:
        return re.sub(r"(\d)$", lambda m: str((int(m.group()) + 3) % 10), text)
    return text


class _Handler(BaseHTTPRequestHandler):
    fault = "healthy"
    rng = random.Random()

    def log_message(self, *args: Any) -> None:
        pass

    def _send(self, status: int, payload: dict[str, Any]) -> None:
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        if self.path.endswith("/models"):
            self._send(200, {"object": "list", "data": [{"id": "fake-model", "object": "model", "max_model_len": CONTEXT_WINDOW}]})
        else:
            self._send(404, {"error": {"message": "not found"}})

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        if not self.path.endswith("/chat/completions") or not body.get("messages"):
            self._send(404, {"error": {"message": "not found"}})
            return
        self._send(200, _answer(body, self.fault, self.rng))


class FakeServer:
    def __init__(self, fault: str = "healthy", port: int = 0, host: str = "127.0.0.1"):
        if fault not in FAULTS:
            raise ValueError(f"unknown fault {fault!r}; choose from {sorted(FAULTS)}")
        handler = type("Handler", (_Handler,), {"fault": fault, "rng": random.Random()})
        self.httpd = ThreadingHTTPServer((host, port), handler)
        self.httpd.daemon_threads = True
        self._handler = handler
        self.base_url = f"http://{host}:{self.httpd.server_address[1]}/v1"

    def set_fault(self, fault: str) -> None:
        self._handler.fault = fault

    def start(self) -> "FakeServer":
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        return self

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
