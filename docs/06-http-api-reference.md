# 6. HTTP API reference

The command `inferdrift serve` starts the server. All request bodies and all
replies are JSON. The web interface is at the route `/`.

## 6.1 Access control

If the server has a token, each request to a `/v1` route must contain this
header:

```
Authorization: Bearer <token>
```

Without the correct header the server replies with status 401. The routes `/`
and `/healthz` do not need the header.

## 6.2 Common objects

### The endpoint object

| Field | Type | Mandatory | Function |
|---|---|---|---|
| `base_url` | string | Yes | The base URL of the endpoint |
| `model` | string | Yes | The model name |
| `api_key` | string | No | The API key. The server keeps it in memory only. |
| `api_key_env` | string | No | An environment variable of the server that contains the API key |
| `extra_body` | object | No | Fields that inferdrift adds to each request |
| `concurrency` | integer | No | The maximum number of requests at the same time. The default is 8. |
| `timeout` | number | No | The time limit for one request in seconds. The default is 300. |

### The options object

| Field | Default | Function |
|---|---|---|
| `seed` | 1234 | The seed |
| `context_window` | From `/models` | The claimed context window in tokens |
| `max_output` | 1024 | The output length for the `contract` method |
| `long_max_tokens` | 4096 | The token limit for the `long_output` tasks |
| `answer_max_tokens` | 2048 | The token limit for `tools` and `capability` answers |
| `exec_code` | false | Run the code that the model writes |

### The decision fields

The routes `/v1/checks` and `/v1/compare` accept `max_rounds`, `alpha`,
`beta`, `delta` and `floors`. `floors` is an object, for example
`{"tools.schema": 0.95}`.

### The `checks` field

`checks` is a list of method names. If you omit it, the server uses all methods.

## 6.3 Jobs

A baseline, a check, a comparison and a run are jobs. A job operates in the
background. The request returns immediately with status 202 and a `job_id`.

| Route | Body fields | Function |
|---|---|---|
| `POST /v1/baselines` | `endpoint`, `id`, `runs`, `checks`, `options` | Record a baseline and keep it with the name `id` |
| `POST /v1/checks` | `baseline_id`, `endpoint` (optional), `checks`, decision fields | Compare an endpoint with a stored baseline |
| `POST /v1/compare` | `endpoint`, `reference`, `runs`, `checks`, `options`, decision fields | Compare a target with a reference |
| `POST /v1/runs` | `endpoint`, `checks`, `options` | Do one run with no reference |
| `GET /v1/jobs/{job_id}` | None | Get the status and the report of one job |
| `GET /v1/jobs` | None | Get the 50 most recent jobs, without their reports |
| `POST /v1/jobs/{job_id}/investigate` | None | Start an investigation of a completed job. Refer to section 12.2. |

### The job object

| Field | Function |
|---|---|
| `job_id` | The identifier of the job |
| `type` | `baselines`, `checks`, `compare` or `runs` |
| `status` | `running`, `done` or `error` |
| `progress` | A short text, while the status is `running` |
| `result` | `pass`, `fail`, `inconclusive` or `error`, when the status is `done` |
| `report` | The report object, when the status is `done` |
| `error` | The cause, when the status is `error` |
| `investigation` | `status`, `output` and `error` of the investigation, if one was started |
| `created`, `finished` | Times in seconds since 1970 |

### The report object

| Field | Function |
|---|---|
| `mode` | `baseline`, `check`, `compare` or `run` |
| `status` | The result of the report |
| `base_url`, `model` | The endpoint that was examined |
| `gates` | A list. Each item has `check`, `name`, `passed`, `detail` and `failed_at_baseline`. |
| `metrics` | A list. Each item has `check`, `metric`, `status`, `passes`, `trials`, `rate`, `expected_rate`, `floor` and `failures`. |
| `regressions` | Methods that operated at the baseline and that the endpoint now rejects |
| `skipped` | Methods that could not operate, with the cause |
| `notes`, `errors` | Lists of text |
| `diagnosis` | The list of probable causes. Refer to section 12.1. |
| `rounds`, `requests`, `seconds` | The quantity of work |
| `evidence` | The path of the evidence file |

`expected_rate` is the baseline rate without the correction of section 4.2.
Each item of `failures` has `item` and `detail`. A report contains a maximum
of 5 failures for each metric.

### Example

```bash
curl -X POST localhost:8400/v1/baselines -d '{
  "id": "prod", "runs": 20,
  "endpoint": {"base_url": "http://localhost:8000/v1", "model": "my-model", "api_key_env": "MY_KEY"}
}'
# {"job_id": "3f9a1c2b7d10", "status": "running", ...}

curl localhost:8400/v1/jobs/3f9a1c2b7d10

curl -X POST localhost:8400/v1/checks -d '{"baseline_id": "prod", "checks": ["tools", "logprob"]}'
```

## 6.4 Baselines

| Route | Function |
|---|---|
| `GET /v1/baselines` | Get the list of stored baselines with `id`, `model`, `base_url`, `created` and `runs` |
| `GET /v1/baselines/{id}` | Get one baseline file |

A baseline `id` can contain letters, digits, `.`, `_` and `-`. The maximum
length is 64 characters.

## 6.5 Monitors

Refer to [8. Monitors, analytics and alerts](08-monitors-analytics-alerts.md)
for the behavior of a monitor.

| Route | Function |
|---|---|
| `POST /v1/monitors` | Create a monitor. The server starts to record the baseline. Status 201. |
| `GET /v1/monitors` | Get all monitors |
| `GET /v1/monitors/{id}` | Get one monitor |
| `POST /v1/monitors/{id}/run` | Start a check immediately |
| `POST /v1/monitors/{id}/pause` | Stop the scheduled checks |
| `POST /v1/monitors/{id}/resume` | Start the scheduled checks again |
| `POST /v1/monitors/{id}/rebaseline` | Record a new baseline. This erases the history. |
| `POST /v1/monitors/{id}/key` | Supply the API key again. The body is `{"api_key": "..."}`. |
| `DELETE /v1/monitors/{id}` | Delete the monitor |

### Body of `POST /v1/monitors`

| Field | Default | Function |
|---|---|---|
| `endpoint` | None (mandatory) | The endpoint object |
| `name` | The model name | The name of the monitor. The server makes the `id` from the name. |
| `interval_minutes` | 60 | The interval between two checks |
| `baseline_runs` | 20 | The number of runs for the baseline |
| `webhook_url` | None | The address for alerts |
| `checks` | All methods | The methods to use |
| `options` | Defaults | The options object |

### The monitor object

| Field | Function |
|---|---|
| `id`, `name`, `created` | Identification |
| `endpoint` | The endpoint object, without `api_key` |
| `phase` | `baselining`, `ready`, `baseline_failed` or `needs_key` |
| `problem` | The cause, when the phase is `baseline_failed` or `needs_key` |
| `paused`, `running` | Booleans |
| `status` | The result of the last check that gave a decision |
| `last_run` | The time of the start of the last check |
| `last_alert` | `ts`, `event` and `error` of the last alert |
| `history` | A list of the last 300 checks. Each item has `ts`, `job_id`, `status`, `failing`, `rates` and `error`. |
| `stats` | The analytics object. Refer to section 8.4. |

## 6.6 Other routes

| Route | Function |
|---|---|
| `GET /v1/methods` | Get the list of methods with `name`, `title`, `description` and `needs_baseline` |
| `GET /v1/config` | Get the optional functions of this server: `investigate` and `version` |
| `GET /healthz` | Get `{"status": "ok", "version": "..."}` |
| `GET /` | Get the web interface |

## 6.7 Errors

| Status | Cause |
|---|---|
| 400 | A field is missing or incorrect. The reply contains `error`. |
| 401 | The token is missing or incorrect |
| 404 | The route, the job or the monitor does not exist |
