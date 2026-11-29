"""Sequential test used to decide whether a pass rate has dropped.

Every sampled metric is reduced to pass/fail trials. Each trial belongs to an
item (one prompt), and the baseline gives that item's own pass rate, so a
prompt the model always got wrong does not count against the endpoint.

The test is Wald's sequential probability ratio test:
    H0: every item still passes at its baseline rate p0
    H1: every item passes at p0 - delta
Trials are added a whole round at a time and the thresholds are checked
between rounds (call `decide`). Prompts run in a fixed order, so checking
after every single trial would let the early prompts settle the verdict before
the later ones were counted.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

EPS = 1e-3


def smoothed_rate(passes: int, total: int) -> float:
    """Baseline pass rate, pulled away from 0 and 1 so a single miss is not infinite evidence."""
    return (passes + 0.5) / (total + 1.0)


def degraded_rate(p0: float, delta: float) -> float:
    """The rate H1 assumes. Never goes below half the baseline rate."""
    return min(max(p0 - delta, p0 / 2.0, EPS), 1.0 - EPS)


@dataclass
class Verdict:
    status: str  # "ok", "degraded" or "inconclusive"
    llr: float
    upper: float
    lower: float
    trials: int
    passes: int
    expected_rate: float

    @property
    def observed_rate(self) -> float:
        return self.passes / self.trials if self.trials else float("nan")


class Sprt:
    def __init__(self, alpha: float = 0.01, beta: float = 0.05, delta: float = 0.10):
        self.alpha, self.beta, self.delta = alpha, beta, delta
        self.upper = math.log((1 - beta) / alpha)
        self.lower = math.log(beta / (1 - alpha))
        self.llr = 0.0
        self.trials = 0
        self.passes = 0
        self._expected = 0.0
        self.status = "inconclusive"

    def add(self, passed: bool, p0: float) -> None:
        if self.status != "inconclusive":
            return  # a decision is final
        p0 = min(max(p0, EPS), 1.0 - EPS)
        p1 = degraded_rate(p0, self.delta)
        self.llr += math.log(p1 / p0) if passed else math.log((1 - p1) / (1 - p0))
        self.trials += 1
        self.passes += int(passed)
        self._expected += p0

    def decide(self) -> str:
        if self.status == "inconclusive":
            if self.llr >= self.upper:
                self.status = "degraded"
            elif self.llr <= self.lower:
                self.status = "ok"
        return self.status

    def verdict(self) -> Verdict:
        expected = self._expected / self.trials if self.trials else float("nan")
        return Verdict(self.status, self.llr, self.upper, self.lower, self.trials, self.passes, expected)
