# 8. Monitors, analytics and alerts

A monitor does a check of one endpoint on a schedule. The server
(`inferdrift serve`) contains the scheduler. You control monitors from the web
interface, from the command `inferdrift monitor`, or from the HTTP API.

## 8.1 The life of a monitor

1. You create the monitor. You give the endpoint and the interval.
2. The monitor records a baseline. The phase is `baselining`.
3. When the baseline is complete, the phase changes to `ready`.
4. The scheduler starts a check when the interval since the last check has elapsed.
5. Each check adds one item to the history.
6. When the result changes, the monitor sends an alert.

The scheduler examines all monitors each 2 seconds. A monitor does not start
a new check while a check of that monitor is in progress.

## 8.2 Phases and states

| Phase | Meaning | Action |
|---|---|---|
| `baselining` | The baseline is being recorded | Wait |
| `ready` | The monitor does scheduled checks | None |
| `baseline_failed` | The baseline had an error. `problem` gives the cause. | Correct the cause, then record a new baseline |
| `needs_key` | The server started again and the API key was only in memory | Supply the key again |

The web interface and the command line show one state for each monitor:

| State | Condition |
|---|---|
| Learning the baseline | The phase is `baselining` |
| Needs its API key | The phase is `needs_key` |
| Could not learn the baseline | The phase is `baseline_failed` |
| Paused | The monitor is paused |
| Healthy | The last decided check passed |
| Got worse | The last decided check failed |
| Could not run the check | The last check had an error |
| Waiting for the first check | No check is complete |

An `inconclusive` check does not change the state when a decided check came
before it.

## 8.3 Create a monitor

### From the web interface

1. Open the address of the server in a browser.
2. Click **Watch an endpoint**.
3. Enter the endpoint URL and the model name.
4. If the model reasons before it answers, select **This is a reasoning model**.
5. Select the interval and the number of baseline runs.
6. Optional: enter the alert webhook.
7. Click **Start watching**.

### From the command line

```bash
inferdrift monitor add --base-url http://localhost:8000/v1 --model my-model \
    --every 60 --webhook https://hooks.slack.com/services/...
```

### From the HTTP API

```bash
curl -X POST localhost:8400/v1/monitors -d '{
  "name": "prod llama", "interval_minutes": 60,
  "endpoint": {"base_url": "http://localhost:8000/v1", "model": "my-model", "api_key_env": "MY_KEY"},
  "webhook_url": "https://hooks.slack.com/services/..."
}'
```

## 8.4 Analytics

inferdrift calculates the analytics from the history of the monitor. The
history contains the last 300 checks. The HTTP API supplies the analytics in
the field `stats` of the monitor object.

| Field | Meaning |
|---|---|
| `state` | The state of section 8.2 |
| `checks` | The number of checks in the history |
| `healthy` | The share of decided checks that passed. Checks with the result `inconclusive` or `error` are not included. |
| `incidents` | The list of incidents |
| `longest_incident_seconds` | The duration of the longest incident |
| `breaks_most` | The metric that failed in the largest number of checks, and that number |
| `in_current_state_since` | The time of the first check of the current continuous sequence of equal results |
| `tests` | For each metric: `latest`, `lowest`, and `series` (the pass rates of the last 40 checks) |

### Incidents

An incident starts with a failed check. It continues while each subsequent
check fails. It ends with the first check that passes. A check with the
result `inconclusive` or `error` does not start an incident and does not end
one.

Each incident has these fields:

| Field | Meaning |
|---|---|
| `start` | The time of the first failed check |
| `end` | The time of the last check of the incident |
| `open` | `true` while the incident continues |
| `seconds` | The duration. For an open incident, the duration to the present time. |
| `checks` | The number of failed checks |
| `failing` | All metrics and gates that failed during the incident |
| `job_id` | The job of the first failed check. Use it to get the full report. |

### Where to see the analytics

- **Web interface.** The top of the page shows the totals for all monitors and
  a time line for each monitor. The detail of a monitor shows its figures, its
  incidents, and the pass rate of each metric as a graph.
- **Command line.** `inferdrift monitor list` shows one line for each monitor.
  `inferdrift monitor show ID` shows the figures, the incidents and the trend.

## 8.5 Alerts

If a monitor has a webhook address, it sends an HTTP POST request when the
result changes.

| Event | Condition |
|---|---|
| `degraded` | A check fails and the previous decided result was not a failure |
| `recovered` | A check passes and the previous decided result was a failure |

The monitor sends one alert for each change. It does not send an alert for
each failed check. A check with the result `inconclusive` or `error` does not
cause an alert.

The body of the request is JSON:

| Field | Content |
|---|---|
| `text` | A sentence for a person to read |
| `event` | `degraded` or `recovered` |
| `monitor` | The `id` of the monitor |
| `failing` | The metrics and gates that failed |
| `job_id` | The job that contains the full report |

Slack incoming webhooks read the field `text`. You can thus use a Slack
webhook address without a change.

If the request fails, the monitor records the error in `last_alert.error`.
It does not send the alert again.

## 8.6 API keys of monitors

A monitor needs the API key for each scheduled check. There are two procedures.

| Procedure | How | After the server starts again |
|---|---|---|
| Key in the environment of the server | Give `api_key_env` in the endpoint object (HTTP API) | The monitor continues |
| Key in memory | Give `api_key` (HTTP API), enter the key (web interface), or use `--api-key-env` with `monitor add` | The phase changes to `needs_key`. Supply the key again. |

inferdrift does not write an API key to disk in either procedure.

## 8.7 Operation without a server

The command `inferdrift watch` does the same loop in the foreground. It reads
a baseline file, does a check at each interval, writes one line for each
check, and sends the same alerts. It keeps no history and has no analytics.
