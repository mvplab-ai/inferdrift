"""The rule-based diagnosis and the operator-configured investigator."""

import asyncio
import json
import sys
import threading
import time
import urllib.error
import urllib.request

import pytest

from inferdrift.checks import ALL, Options
from inferdrift.client import Client
from inferdrift.diagnose import diagnose
from inferdrift.fakeserver import FakeServer
from inferdrift.runner import build_baseline, run_checks
from inferdrift.server import Service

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
    return asyncio.run(go())[0]


def report_for(server, fault, baseline):
    async def go():
        client = Client(server.base_url, "fake-model")
        try:
            return await run_checks(client, ALL, OPTS, baseline)
        finally:
            await client.close()

    server.set_fault(fault)
    return asyncio.run(go()).to_dict()


@pytest.mark.parametrize("fault, cause", [
    ("quantized", "precision"),
    ("swap", "different model"),
    ("broken-tools", "tool-call"),
    ("ignore-params", "ignores"),
    ("truncate-context", "context"),
])
def test_each_fault_gets_its_cause_first(server, baseline, fault, cause):
    found = diagnose(report_for(server, fault, baseline))
    assert found and cause in found[0]["cause"].lower(), [f["cause"] for f in found]
    assert found[0]["evidence"] and all(isinstance(e, str) for e in found[0]["evidence"])
    assert found[0]["next"]


def test_a_healthy_endpoint_has_no_diagnosis(server, baseline):
    assert diagnose(report_for(server, "healthy", baseline)) == []


def test_quantization_is_not_called_a_swap_and_the_reverse(server, baseline):
    quant = [f["cause"].lower() for f in diagnose(report_for(server, "quantized", baseline))]
    swap = [f["cause"].lower() for f in diagnose(report_for(server, "swap", baseline))]
    assert not any("different model" in c for c in quant)
    assert "different model" in swap[0]


def test_the_report_carries_its_diagnosis(server, baseline):
    report = report_for(server, "broken-tools", baseline)
    assert report["diagnosis"] and "tool-call" in report["diagnosis"][0]["cause"].lower()


# ---------- investigator

def _call(base, method, path, body=None):
    req = urllib.request.Request(base + path, method=method, data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def _serve(tmp_path, **kwargs):
    httpd = Service(tmp_path, **kwargs).make_server(port=0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}"


def _wait(base, job_id, key="status", done=lambda j: j["status"] != "running"):
    for _ in range(300):
        _, job = _call(base, "GET", f"/v1/jobs/{job_id}")
        if done(job):
            return job
        time.sleep(0.1)
    raise AssertionError("timed out")


def _failed_job(base, good, bad):
    _, job = _call(base, "POST", "/v1/baselines", {"id": "b", "runs": 3, "checks": ["tools", "logprob", "capability"], "endpoint": {"base_url": good.base_url, "model": "fake-model"}})
    _wait(base, job["job_id"])
    _, job = _call(base, "POST", "/v1/checks", {"baseline_id": "b", "endpoint": {"base_url": bad.base_url, "model": "fake-model", "api_key": "sk-secret-value"}})
    done = _wait(base, job["job_id"])
    assert done["result"] == "fail"
    return done


def test_investigator_gets_the_incident_on_stdin_and_its_output_is_stored(tmp_path):
    good, bad = FakeServer().start(), FakeServer("quantized").start()
    probe = f"{sys.executable} -c \"import sys, json; d = json.load(sys.stdin); print('SAW', d['report']['status'], len(d['diagnosis']), sorted(d))\""
    httpd, base = _serve(tmp_path, investigate_cmd=probe)
    try:
        assert _call(base, "GET", "/v1/config")[1]["investigate"] is True
        job = _failed_job(base, good, bad)
        status, _ = _call(base, "POST", f"/v1/jobs/{job['job_id']}/investigate", {"cmd": "echo hacked", "command": "echo hacked"})
        assert status == 202
        done = _wait(base, job["job_id"], done=lambda j: (j.get("investigation") or {}).get("status") in ("done", "error"))
        out = done["investigation"]
        assert out["status"] == "done" and out["output"].startswith("SAW fail") and "hacked" not in out["output"]
        assert "evidence" in out["output"] and "instructions" in out["output"]
        assert "sk-secret-value" not in json.dumps(done)
    finally:
        httpd.shutdown(); good.stop(); bad.stop()


def test_investigate_is_refused_when_the_operator_did_not_configure_it(tmp_path):
    good, bad = FakeServer().start(), FakeServer("quantized").start()
    httpd, base = _serve(tmp_path)
    try:
        assert _call(base, "GET", "/v1/config")[1]["investigate"] is False
        job = _failed_job(base, good, bad)
        status, body = _call(base, "POST", f"/v1/jobs/{job['job_id']}/investigate", {"cmd": "echo hacked"})
        assert status == 400 and "not configured" in body["error"]
    finally:
        httpd.shutdown(); good.stop(); bad.stop()


def test_a_failing_investigator_is_reported_not_hidden(tmp_path):
    good, bad = FakeServer().start(), FakeServer("quantized").start()
    httpd, base = _serve(tmp_path, investigate_cmd=f"{sys.executable} -c \"import sys; print('partial'); sys.exit(3)\"")
    try:
        job = _failed_job(base, good, bad)
        _call(base, "POST", f"/v1/jobs/{job['job_id']}/investigate", {})
        out = _wait(base, job["job_id"], done=lambda j: (j.get("investigation") or {}).get("status") in ("done", "error"))["investigation"]
        assert out["status"] == "error" and "exit code 3" in out["error"] and "partial" in out["output"]
    finally:
        httpd.shutdown(); good.stop(); bad.stop()
