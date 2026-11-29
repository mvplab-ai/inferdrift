import json
import time
import urllib.request

import pytest

import inferdrift
from inferdrift.fakeserver import FakeServer
from inferdrift.server import Service

OPTS = inferdrift.Options(exec_code=True, max_output=200)


@pytest.fixture()
def pair():
    good, bad = FakeServer().start(), FakeServer("quantized").start()
    yield good, bad
    good.stop()
    bad.stop()


def test_compare_with_live_reference(pair, tmp_path):
    good, bad = pair
    ref = inferdrift.Endpoint(good.base_url, "fake-model")
    same = inferdrift.compare(inferdrift.Endpoint(good.base_url, "fake-model"), ref, runs=3, options=OPTS)
    assert same.status == "pass" and same.mode == "compare"
    worse = inferdrift.compare(inferdrift.Endpoint(bad.base_url, "fake-model"), ref, runs=3, options=OPTS, evidence_dir=tmp_path)
    assert worse.status == "fail"
    assert (tmp_path / "requests.jsonl").exists() and (tmp_path / "reference-requests.jsonl").exists()


def test_api_key_is_sent_but_never_logged(pair, tmp_path):
    good, _ = pair
    target = inferdrift.Endpoint(good.base_url, "fake-model", api_key="sk-secret-value")
    data, report = inferdrift.baseline(target, runs=1, checks=["tools"], evidence_dir=tmp_path)
    assert "sk-secret-value" not in json.dumps(data)
    assert "sk-secret-value" not in (tmp_path / "requests.jsonl").read_text()


def test_stale_baseline_is_rejected():
    with pytest.raises(ValueError):
        inferdrift.check({"probe_set": -1})


def _call(base, method, path, body=None, token=None):
    req = urllib.request.Request(base + path, method=method, data=json.dumps(body).encode() if body is not None else None)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def _wait(base, job_id, token):
    for _ in range(300):
        _, job = _call(base, "GET", f"/v1/jobs/{job_id}", token=token)
        if job["status"] != "running":
            return job
        time.sleep(0.1)
    raise AssertionError("job did not finish")


def test_http_api(pair, tmp_path):
    good, bad = pair
    httpd = Service(tmp_path, token="t0ken").make_server(port=0)
    import threading

    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        assert _call(base, "GET", "/healthz")[0] == 200
        assert _call(base, "GET", "/v1/baselines")[0] == 401
        assert _call(base, "POST", "/v1/runs", {"endpoint": {"model": "x"}}, "t0ken")[0] == 400
        assert _call(base, "POST", "/v1/checks", {"baseline_id": "../../etc/passwd"}, "t0ken")[0] == 400

        options = {"exec_code": True, "max_output": 200}
        endpoint = {"base_url": good.base_url, "model": "fake-model", "api_key": "sk-secret-value"}
        status, job = _call(base, "POST", "/v1/baselines", {"id": "prod", "endpoint": endpoint, "runs": 3, "options": options}, "t0ken")
        assert status == 202
        assert _wait(base, job["job_id"], "t0ken")["status"] == "done"
        assert _call(base, "GET", "/v1/baselines", token="t0ken")[1]["baselines"][0]["id"] == "prod"

        _, job = _call(base, "POST", "/v1/checks", {"baseline_id": "prod"}, "t0ken")
        assert _wait(base, job["job_id"], "t0ken")["result"] == "pass"
        _, job = _call(base, "POST", "/v1/checks", {"baseline_id": "prod", "endpoint": {"base_url": bad.base_url, "model": "fake-model"}}, "t0ken")
        done = _wait(base, job["job_id"], "t0ken")
        assert done["result"] == "fail" and done["report"]["metrics"]

        _, job = _call(base, "POST", "/v1/compare", {"endpoint": {"base_url": bad.base_url, "model": "fake-model"}, "reference": endpoint, "runs": 3, "options": options}, "t0ken")
        assert _wait(base, job["job_id"], "t0ken")["result"] == "fail"
        _, job = _call(base, "POST", "/v1/runs", {"endpoint": endpoint, "options": options}, "t0ken")
        assert _wait(base, job["job_id"], "t0ken")["result"] == "pass"

        stored = "".join(p.read_text() for p in tmp_path.rglob("*") if p.is_file())
        assert "sk-secret-value" not in stored
    finally:
        httpd.shutdown()


def test_ui_is_served(tmp_path):
    import threading

    httpd = Service(tmp_path, token="t0ken").make_server(port=0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{httpd.server_address[1]}/") as r:
            assert r.status == 200 and b"inferdrift" in r.read()
    finally:
        httpd.shutdown()


def test_monitor_checks_on_schedule_and_alerts(tmp_path):
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    alerts = []

    class Hook(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            alerts.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.end_headers()

    hook = HTTPServer(("127.0.0.1", 0), Hook)
    threading.Thread(target=hook.serve_forever, daemon=True).start()
    fake = FakeServer().start()
    service = Service(tmp_path)
    service.start_scheduler(every=0.2)

    def wait(cond, what):
        for _ in range(400):
            if cond():
                return
            time.sleep(0.1)
        raise AssertionError(f"timed out waiting for {what}")

    try:
        status, mon = service.handle("POST", "/v1/monitors", {
            "name": "prod llama", "interval_minutes": 0.01, "baseline_runs": 3, "checks": ["tools", "logprob", "capability"],
            "endpoint": {"base_url": fake.base_url, "model": "fake-model", "api_key": "sk-secret-value"},
            "webhook_url": f"http://127.0.0.1:{hook.server_address[1]}/hook",
        }, None)
        assert status == 201 and mon["id"] == "prod-llama" and mon["phase"] == "baselining"
        mon = service.monitors["prod-llama"]
        wait(lambda: any(h["status"] == "pass" for h in mon["history"]), "a passing check")
        assert not alerts and mon["status"] == "pass"

        fake.set_fault("quantized")
        wait(lambda: alerts, "a degraded alert")
        # A check already in flight when the fault starts sees only part of it, so do not pin which tests fail.
        assert alerts[0]["event"] == "degraded" and alerts[0]["failing"] and "got worse" in alerts[0]["text"]

        fake.set_fault("healthy")
        wait(lambda: len(alerts) >= 2, "a recovered alert")
        assert alerts[1]["event"] == "recovered"
        assert sum(a["event"] == "degraded" for a in alerts) == 1  # one alert per change, not per failing check

        stats = service.handle("GET", "/v1/monitors/prod-llama", None, None)[1]["stats"]
        assert stats["state"] == "Healthy" and 0 < stats["healthy"] < 1
        assert len(stats["incidents"]) == 1 and stats["incidents"][0]["open"] is False
        assert stats["breaks_most"] and "capability.math" in stats["tests"]

        assert service.handle("POST", "/v1/monitors/prod-llama/pause", {}, None)[1]["paused"] is True
        assert "sk-secret-value" not in "".join(p.read_text() for p in tmp_path.rglob("*") if p.is_file())
        reloaded = Service(tmp_path).monitors["prod-llama"]  # after a restart the key is gone and the monitor says so
        assert reloaded["phase"] == "needs_key" and len(reloaded["history"]) >= 2
        assert service.handle("DELETE", "/v1/monitors/prod-llama", None, None)[0] == 200
    finally:
        service.monitors.clear()
        fake.stop()
        hook.shutdown()
