# 5. Command line reference

The command is `inferdrift`. It has ten subcommands.

| Subcommand | Function |
|---|---|
| `baseline` | Record a baseline of an endpoint |
| `check` | Compare an endpoint with a baseline |
| `compare` | Compare a target with a reference |
| `run` | Do one run with no reference |
| `watch` | Do a check again and again, in the foreground |
| `serve` | Start the web interface and the HTTP API |
| `monitor` | Control the monitors of a server that is in operation |
| `methods` | Show the list of methods |
| `diagnose` | Show the probable causes for a stored report |
| `fake` | Start a simulated endpoint |

## 5.1 Options for the endpoint

These options apply to `baseline`, `check`, `compare`, `run` and `watch`.

| Option | Default | Function |
|---|---|---|
| `--base-url URL` | None | The base URL of the endpoint, for example `http://localhost:8000/v1` |
| `--model NAME` | None | The model name that inferdrift sends |
| `--api-key-env NAME` | `INFERDRIFT_API_KEY` | The environment variable that contains the API key |
| `--checks LIST` | `all` | The methods to use, with commas between the names |
| `--extra-body JSON` | None | Fields that inferdrift adds to each request |
| `--concurrency N` | 8 | The maximum number of requests at the same time |
| `--timeout SECONDS` | 300 | The time limit for one request |
| `--evidence-dir DIR` | `.inferdrift/runs` | The directory for the evidence |
| `--json FILE` | None | Write the report to this file as JSON |
| `-v`, `--verbose` | Off | Show the failed probes of each metric |
| `-q`, `--quiet` | Off | Do not show progress |

`--base-url` and `--model` are mandatory for `baseline`, `compare` and `run`.
For `check` and `watch` they are optional. If you omit them, inferdrift uses
the values in the baseline.

inferdrift tries a request again after an HTTP 429 status, an HTTP 5xx
status, or a network error. It tries 3 more times with an increasing delay.

## 5.2 Options for the probes

These options apply to `baseline`, `compare` and `run`. A check always uses
the values that are in the baseline.

| Option | Default | Function |
|---|---|---|
| `--seed N` | 1234 | The seed that inferdrift sends with each probe |
| `--context-window TOKENS` | From `/models` | The claimed context window |
| `--max-output TOKENS` | 1024 | The output length for the `contract` method |
| `--long-max-tokens TOKENS` | 4096 | The token limit for the `long_output` tasks |
| `--answer-max-tokens TOKENS` | 2048 | The token limit for the `tools` and `capability` answers |
| `--exec-code` | Off | Run the code that the model writes. Refer to the warning in section 3.6. |

## 5.3 Options for the decision

These options apply to `check`, `compare` and `watch`. Refer to
[4. Verdicts and statistics](04-verdicts-and-statistics.md).

| Option | Default | Function |
|---|---|---|
| `--max-rounds N` | 5 | The maximum number of rounds |
| `--alpha P` | 0.01 | The probability of a false alarm for one metric |
| `--beta P` | 0.05 | The probability that a decrease of `--delta` is not found |
| `--delta D` | 0.10 | The smallest decrease in pass rate that causes an alarm |
| `--floor METRIC=RATE` | None | A minimum rate for one metric. You can use the option more than one time. |
| `--strict` | Off | Give exit code 1 for an `inconclusive` result |

## 5.4 `baseline`

```bash
inferdrift baseline --base-url URL --model NAME [--runs N] [-o FILE]
```

| Option | Default | Function |
|---|---|---|
| `--runs N` | 20 | The number of runs |
| `-o FILE`, `--output FILE` | `inferdrift-baseline.json` | The baseline file |

Exit code 0: the baseline is complete. Exit code 2: one or more methods had an error.

## 5.5 `check`

```bash
inferdrift check [--baseline FILE] [--base-url URL] [--model NAME]
```

| Option | Default | Function |
|---|---|---|
| `--baseline FILE` | `inferdrift-baseline.json` | The baseline file |

To examine a different deployment of the same model, give `--base-url` or
`--model`. The reference data stays the same.

Exit codes: 0 for `pass` or `inconclusive`, 1 for `fail`, 2 for `error`.

## 5.6 `compare`

```bash
inferdrift compare --base-url URL --model NAME --ref-base-url URL
```

| Option | Default | Function |
|---|---|---|
| `--ref-base-url URL` | None (mandatory) | The base URL of the reference |
| `--ref-model NAME` | The value of `--model` | The model name on the reference |
| `--ref-api-key-env NAME` | The value of `--api-key-env` | The environment variable with the API key of the reference |
| `--runs N` | 5 | The number of runs on the reference |

inferdrift does not keep the temporary baseline. The exit codes are the same
as for `check`.

## 5.7 `run`

```bash
inferdrift run --base-url URL --model NAME [--floor METRIC=RATE]
```

Exit codes: 0 when all gates pass and no metric is below a minimum rate, 1
when not, 2 for an error.

## 5.8 `watch`

```bash
inferdrift watch [--baseline FILE] [--every MINUTES] [--webhook URL]
```

| Option | Default | Function |
|---|---|---|
| `--baseline FILE` | `inferdrift-baseline.json` | The baseline file |
| `--every MINUTES` | 60 | The interval between two checks |
| `--webhook URL` | None | The address for alerts. Refer to section 8.5. |

The command does not stop. It writes one line for each check. Push Ctrl-C to
stop it. If the endpoint cannot be reached, the command records an error and
continues.

## 5.9 `serve`

```bash
inferdrift serve [--host HOST] [--port PORT] [--data-dir DIR]
```

| Option | Default | Function |
|---|---|---|
| `--host HOST` | `127.0.0.1` | The network address to listen on |
| `--port PORT` | 8400 | The port |
| `--data-dir DIR` | `.inferdrift` | The directory for baselines, reports, monitors and evidence |
| `--token-env NAME` | `INFERDRIFT_SERVER_TOKEN` | The environment variable that contains the access token |
| `--investigate-cmd COMMAND` | The variable `INFERDRIFT_INVESTIGATE_CMD` | The command for investigations. Refer to section 12.2. |

If `--host` is not a local address and no token is set, the command stops
with an error.

## 5.10 `monitor`

```bash
inferdrift monitor [--server URL] ACTION
```

| Option | Default | Function |
|---|---|---|
| `--server URL` | `http://127.0.0.1:8400`, or the variable `INFERDRIFT_SERVER` | The address of the server |
| `--token-env NAME` | `INFERDRIFT_SERVER_TOKEN` | The environment variable that contains the access token |

| Action | Function |
|---|---|
| `list` | Show all monitors with state, healthy share, incidents and history |
| `add` | Create a monitor |
| `show ID` | Show the figures, the incidents and the trend of each metric |
| `run ID` | Start a check immediately |
| `pause ID` | Stop the scheduled checks |
| `resume ID` | Start the scheduled checks again |
| `rebaseline ID` | Record a new baseline. This erases the history of the monitor. |
| `rm ID` | Delete the monitor |

Options for `add`:

| Option | Default | Function |
|---|---|---|
| `--base-url URL` | None (mandatory) | The base URL of the endpoint |
| `--model NAME` | None (mandatory) | The model name |
| `--name TEXT` | The model name | The name of the monitor |
| `--every MINUTES` | 60 | The interval between two checks |
| `--runs N` | 20 | The number of runs for the baseline |
| `--webhook URL` | None | The address for alerts |
| `--api-key-env NAME` | None | A local environment variable that contains the API key |
| `--extra-body JSON` | None | Fields that inferdrift adds to each request |
| `--checks LIST` | `all` | The methods to use |

`list` and `show` give exit code 1 when a monitor is worse than its baseline.
In the history, `.` is a check that passed and `X` is a check that failed. On
a terminal the marks are colored blocks.

## 5.11 `methods`, `diagnose` and `fake`

`inferdrift diagnose FILE` reads a report in JSON form and shows the diagnosis. Refer to section 12.1.

`inferdrift methods` shows the name, the title and the description of each method.

`inferdrift fake [--fault NAME] [--port PORT]` starts a simulated endpoint.
The default port is 8399. The model name is `fake-model`. Refer to section
2.3 for the fault types.

## 5.12 Environment variables

| Variable | Function |
|---|---|
| `INFERDRIFT_API_KEY` | The API key of the endpoint |
| `INFERDRIFT_SERVER_TOKEN` | The access token of the server |
| `INFERDRIFT_SERVER` | The server address for `inferdrift monitor` |
| `INFERDRIFT_INVESTIGATE_CMD` | The command for investigations |
| `NO_COLOR` | When set, `inferdrift monitor` does not use color |
