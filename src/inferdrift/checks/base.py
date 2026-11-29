"""Shared types for checks.

A check produces two kinds of result:
  - trials: pass/fail samples of a metric, judged against the baseline by the
    sequential test (tool calls, fingerprint, long output, capability);
  - gates: pass/fail facts that need no baseline (a parameter was ignored, the
    context window was truncated).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..client import Client


@dataclass
class Trial:
    metric: str
    item: str
    passed: bool
    detail: str = ""


@dataclass
class Gate:
    name: str
    passed: bool
    detail: str = ""


@dataclass
class Options:
    seed: int = 1234
    context_window: int | None = None
    max_output: int = 1024
    long_max_tokens: int = 4096
    answer_max_tokens: int = 2048  # budget for tool-call and capability answers
    exec_code: bool = False
    floors: dict[str, float] = field(default_factory=dict)


@dataclass
class Outcome:
    trials: list[Trial] = field(default_factory=list)
    gates: list[Gate] = field(default_factory=list)
    skipped: str | None = None  # reason the check could not run on this endpoint
    notes: list[str] = field(default_factory=list)


class Check:
    name = ""
    title = ""
    description = ""
    sampled = True  # False: gates only, run once per invocation

    async def collect(self, client: Client, opts: Options, round_no: int) -> Any:
        """Call the endpoint and return JSON-serialisable observations."""
        raise NotImplementedError

    def build_reference(self, observations: list[Any]) -> Any:
        """Derive what later runs are compared against, from all baseline rounds."""
        return None

    def score(self, obs: Any, reference: Any, opts: Options) -> Outcome:
        raise NotImplementedError
