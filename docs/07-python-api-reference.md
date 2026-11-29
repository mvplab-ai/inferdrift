# 7. Python API reference

Import the package:

```python
import inferdrift
```

The command line and the HTTP server use these same functions.

## 7.1 `Endpoint`

```python
inferdrift.Endpoint(base_url, model, api_key=None, concurrency=8, timeout=300.0, extra_body=None)
```

| Field | Function |
|---|---|
| `base_url` | The base URL of the endpoint |
| `model` | The model name |
| `api_key` | The API key. inferdrift does not write it to disk. |
| `concurrency` | The maximum number of requests at the same time |
| `timeout` | The time limit for one request in seconds |
| `extra_body` | A dictionary of fields that inferdrift adds to each request |

## 7.2 `Options`

```python
inferdrift.Options(seed=1234, context_window=None, max_output=1024, long_max_tokens=4096,
                   answer_max_tokens=2048, exec_code=False, floors={})
```

Refer to section 5.2 for the meaning of each field.

## 7.3 Functions

Each function has an asynchronous form with the prefix `a`: `abaseline`,
`acheck`, `acompare` and `arun`. Use the asynchronous form in a program that
already has an event loop.

### `baseline`

```python
data, report = inferdrift.baseline(endpoint, runs=20, checks=None, options=None,
                                   evidence_dir=None, progress=None)
```

Records a baseline. `data` is a dictionary. Write it to a file as JSON to
keep it. `report` is a `Report`.

### `check`

```python
report = inferdrift.check(baseline, endpoint=None, checks=None, max_rounds=5, alpha=0.01,
                          beta=0.05, delta=0.10, floors=None, evidence_dir=None, progress=None)
```

Compares an endpoint with a baseline. If `endpoint` is `None`, the function
uses the URL and the model name in the baseline. That endpoint then has no
API key. Give an `Endpoint` to supply a key or to examine a different
deployment.

If `endpoint.extra_body` is `None`, the function uses the `extra_body` in the
baseline.

The function raises `ValueError` if the baseline was made with a different
probe set.

### `compare`

```python
report = inferdrift.compare(endpoint, reference, runs=5, checks=None, options=None,
                            max_rounds=5, alpha=0.01, beta=0.05, delta=0.10, floors=None,
                            evidence_dir=None, progress=None)
```

Compares a target with a reference. With `evidence_dir`, the function writes
two files: `requests.jsonl` for the target and `reference-requests.jsonl` for
the reference.

### `run`

```python
report = inferdrift.run(endpoint, checks=None, options=None, evidence_dir=None, progress=None)
```

Does one run with no reference.

### `methods`

```python
inferdrift.methods()   # a list of dictionaries: name, title, description, needs_baseline
```

### Common parameters

| Parameter | Function |
|---|---|
| `checks` | A list of method names. `None` selects all methods. |
| `evidence_dir` | A directory for the evidence. `None` writes no evidence. |
| `progress` | A function that accepts one string. inferdrift calls it at the start of each run. |

## 7.4 `Report`

| Attribute | Function |
|---|---|
| `status` | `pass`, `fail`, `inconclusive` or `error` |
| `mode` | `baseline`, `check`, `compare` or `run` |
| `metrics` | A list of `MetricRow` |
| `gates` | A list of `GateRow` |
| `regressions`, `skipped`, `notes`, `errors` | Refer to section 6.3 |
| `rounds`, `requests`, `seconds`, `evidence` | Refer to section 6.3 |
| `to_dict()` | Gives a dictionary that you can write as JSON |

`MetricRow` has `check`, `metric`, `status`, `passes`, `trials`, `rate`,
`expected_rate`, `floor` and `failures`. `GateRow` has `check`, `name`,
`passed`, `detail` and `failed_at_baseline`.

## 7.5 Example: a gate in a deployment script

```python
import json, sys
import inferdrift

baseline = json.load(open("inferdrift-baseline.json"))
candidate = inferdrift.Endpoint("http://canary.internal:8000/v1", baseline["model"])

report = inferdrift.check(baseline, candidate, checks=["tools", "logprob", "fingerprint"])
for row in report.metrics:
    if row.status == "degraded":
        print(f"{row.check}.{row.metric}: {row.rate:.1%} now, {row.expected_rate:.1%} at the baseline")
sys.exit(0 if report.status == "pass" else 1)
```
