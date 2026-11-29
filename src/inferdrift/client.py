"""Minimal async client for OpenAI-compatible chat endpoints, with an evidence log."""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx


class EndpointError(Exception):
    def __init__(self, status: int, body: str):
        super().__init__(f"HTTP {status}: {body[:300]}")
        self.status = status
        self.body = body


@dataclass
class Reply:
    text: str  # the visible answer
    reasoning: str  # hidden reasoning, when the endpoint returns it separately
    finish_reason: str | None
    tool_calls: list[dict[str, Any]]
    prompt_tokens: int | None
    completion_tokens: int | None
    tokens: list[str] = field(default_factory=list)  # empty when logprobs are unavailable
    logprobs: list[float] = field(default_factory=list)
    top: list[dict[str, float]] = field(default_factory=list)  # per position: candidate token -> logprob
    served_model: str | None = None
    system_fingerprint: str | None = None

    @property
    def output(self) -> str:
        """Everything the model generated, in order: reasoning first, then the answer."""
        return self.reasoning + self.text


class Client:
    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str | None = None,
        concurrency: int = 8,
        timeout: float = 300.0,
        evidence_path: Path | None = None,
        retries: int = 3,
        extra_body: dict[str, Any] | None = None,
    ):
        self.extra_body = extra_body or {}
        self.starved = 0  # replies that ran out of tokens while still reasoning
        self.base_url = base_url.rstrip("/")
        self.model = model
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._http = httpx.AsyncClient(headers=headers, timeout=timeout)
        self._sem = asyncio.Semaphore(concurrency)
        self._retries = retries
        self._evidence = evidence_path.open("a") if evidence_path else None
        self.requests = 0

    async def close(self) -> None:
        await self._http.aclose()
        if self._evidence:
            self._evidence.close()

    async def models(self) -> list[dict[str, Any]]:
        try:
            r = await self._http.get(f"{self.base_url}/models")
            r.raise_for_status()
            return r.json().get("data", [])
        except (httpx.HTTPError, ValueError):
            return []

    async def chat(self, messages: list[dict[str, Any]], tag: str = "", **params: Any) -> Reply:
        """Send one chat completion. `tag` labels the request in the evidence log."""
        body = {"model": self.model, "messages": messages, **params, **self.extra_body}
        async with self._sem:
            data = await self._post(body, tag)
        choice = (data.get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        usage = data.get("usage") or {}
        content = (choice.get("logprobs") or {}).get("content") or []
        reasoning = msg.get("reasoning") or msg.get("reasoning_content") or ""
        if reasoning and not msg.get("content") and not msg.get("tool_calls") and choice.get("finish_reason") == "length":
            self.starved += 1
        return Reply(
            text=msg.get("content") or "",
            reasoning=reasoning,
            finish_reason=choice.get("finish_reason"),
            tool_calls=msg.get("tool_calls") or [],
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            tokens=[t.get("token", "") for t in content],
            logprobs=[float(t.get("logprob", 0.0)) for t in content],
            top=[{c.get("token", ""): float(c.get("logprob", 0.0)) for c in t.get("top_logprobs") or []} for t in content],
            served_model=data.get("model"),
            system_fingerprint=data.get("system_fingerprint"),
        )

    async def _post(self, body: dict[str, Any], tag: str) -> dict[str, Any]:
        last: Exception | None = None
        for attempt in range(self._retries + 1):
            if attempt:
                await asyncio.sleep(min(2**attempt, 20))
            started = time.time()
            try:
                self.requests += 1
                r = await self._http.post(f"{self.base_url}/chat/completions", json=body)
            except httpx.HTTPError as e:
                last = e
                self._log(tag, body, None, repr(e), started)
                continue
            if r.status_code == 429 or r.status_code >= 500:
                last = EndpointError(r.status_code, r.text)
                self._log(tag, body, None, f"HTTP {r.status_code}: {r.text[:500]}", started)
                continue
            if r.status_code >= 400:
                self._log(tag, body, None, f"HTTP {r.status_code}: {r.text[:500]}", started)
                raise EndpointError(r.status_code, r.text)
            try:
                data = r.json()
            except ValueError as e:
                last = e
                self._log(tag, body, None, f"invalid JSON body: {r.text[:500]}", started)
                continue
            self._log(tag, body, data, None, started)
            return data
        raise last if isinstance(last, EndpointError) else EndpointError(0, repr(last))

    def _log(self, tag: str, body: dict, response: dict | None, error: str | None, started: float) -> None:
        if not self._evidence:
            return
        record = {
            "tag": tag,
            "ts": started,
            "seconds": round(time.time() - started, 3),
            "request": body,
            "response": response,
            "error": error,
        }
        self._evidence.write(json.dumps(record, ensure_ascii=False) + "\n")
        self._evidence.flush()
