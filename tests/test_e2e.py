import asyncio

import pytest

from inferdrift.checks import ALL, Options
from inferdrift.client import Client
from inferdrift.fakeserver import FakeServer
from inferdrift.runner import build_baseline, run_checks

OPTS = Options(exec_code=True, max_output=200)


@pytest.fixture(scope="module")
def server():
    s = FakeServer().start()
    yield s
    s.stop()


@pytest.fixture(scope="module")
def baseline(server):
    async def go():
        client = Client(server.base_url, "fake-model")
        try:
            return await build_baseline(client, ALL, OPTS, runs=5)
        finally:
            await client.close()

    server.set_fault("healthy")
    data, report = asyncio.run(go())
    assert not report.errors
    return data


def _check(server, fault, baseline=None):
    async def go():
        client = Client(server.base_url, "fake-model")
        try:
            return await run_checks(client, ALL, OPTS, baseline)
        finally:
            await client.close()

    server.set_fault(fault)
    return asyncio.run(go())


def _bad(report):
    rows = {f"{m.check}.{m.metric}" for m in report.metrics if m.status in ("degraded", "below_floor")}
    return rows | {f"{g.check}.{g.name}" for g in report.gates if not g.passed}


def test_healthy_endpoint_passes(server, baseline):
    report = _check(server, "healthy", baseline)
    assert report.status == "pass", _bad(report)
    assert len(report.gates) == 7
    assert {m.check for m in report.metrics} == {"tools", "logprob", "fingerprint", "long_output", "capability"}


def test_quantization_is_caught(server, baseline):
    bad = _bad(_check(server, "quantized", baseline))
    assert {"fingerprint.text", "fingerprint.logprob", "logprob.shift", "long_output.lines", "capability.math"} <= bad
    assert "logprob.top_token" not in bad  # same model, lower precision: the likeliest token stays put


def test_model_swap_is_caught(server, baseline):
    report = _check(server, "swap", baseline)
    assert {"fingerprint.text", "logprob.shift"} <= _bad(report)
    assert any("system_fingerprint changed" in n for n in report.notes)


def test_broken_tool_calling_is_caught(server, baseline):
    bad = _bad(_check(server, "broken-tools", baseline))
    assert {"tools.trigger", "tools.valid_json", "tools.schema"} <= bad
    assert not any(b.startswith(("fingerprint", "capability", "long_output")) for b in bad)


def test_ignored_parameters_are_caught(server, baseline):
    bad = _bad(_check(server, "ignore-params", baseline))
    assert {"params.temperature_applied", "params.max_tokens_applied", "params.stop_applied"} <= bad


def test_truncated_context_is_caught(server, baseline):
    bad = _bad(_check(server, "truncate-context", baseline))
    assert {"contract.needle_recalled", "contract.prompt_not_truncated", "contract.max_output_honored"} <= bad


def test_run_without_baseline(server):
    assert _check(server, "healthy").status == "pass"
    report = _check(server, "broken-tools")
    assert report.status == "fail" and "tools.valid_json" in _bad(report)
