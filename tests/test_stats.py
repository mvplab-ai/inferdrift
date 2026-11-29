import random

from inferdrift.stats import Sprt, smoothed_rate


def _run(true_rate, baseline_rate, rounds=5, per_round=50, seed=0):
    rng = random.Random(seed)
    t = Sprt()
    for _ in range(rounds):
        for _ in range(per_round):
            t.add(rng.random() < true_rate, baseline_rate)
        if t.decide() != "inconclusive":
            break
    return t.status


def test_unchanged_endpoint_is_ok():
    assert _run(0.98, smoothed_rate(196, 200)) == "ok"


def test_drop_is_detected():
    assert _run(0.75, smoothed_rate(196, 200)) == "degraded"


def test_false_alarm_rate_is_low():
    p0 = smoothed_rate(190, 200)
    alarms = sum(_run(190 / 200, p0, seed=s) == "degraded" for s in range(400))
    assert alarms <= 8  # alpha is 0.01; allow sampling slack


def test_item_that_always_failed_does_not_alarm():
    t = Sprt()
    for _ in range(200):
        t.add(False, smoothed_rate(0, 20))
    assert t.decide() != "degraded"


def test_probes_that_never_passed_do_not_delay_a_verdict():
    """A model that gets 9 of 20 probes right, every time, must read as unchanged within a few rounds."""
    import asyncio

    from inferdrift.checks.base import Check, Outcome, Trial
    from inferdrift.checks import Options
    from inferdrift.runner import build_baseline, run_checks

    class Half(Check):
        name = "half"

        async def collect(self, client, opts, round_no):
            return {}

        def score(self, obs, reference, opts):
            return Outcome(trials=[Trial("m", f"i{i}", i < 9) for i in range(20)])

    class NoClient:
        base_url, model, requests, starved = "x", "y", 0, 0

    async def go():
        data, _ = await build_baseline(NoClient(), [Half()], Options(), runs=5)
        return await run_checks(NoClient(), [Half()], Options(), data)

    report = asyncio.run(go())
    assert report.status == "pass" and report.rounds <= 3
    assert abs(report.metrics[0].rate - 0.45) < 1e-9 and abs(report.metrics[0].expected_rate - 0.45) < 1e-9


def test_documented_results_match_the_recorded_output():
    import pathlib
    import subprocess
    import sys

    script = pathlib.Path(__file__).parent.parent / "docs" / "results" / "verify.py"
    done = subprocess.run([sys.executable, str(script)], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout
