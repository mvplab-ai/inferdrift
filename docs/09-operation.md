# 9. Operation

## 9.1 Deployment patterns

| Pattern | Use | Reference |
|---|---|---|
| A scheduled job | One endpoint, alerts through the exit code | `examples/kubernetes-cronjob.yaml` |
| A step in a pipeline | A gate before a new model version or server version gets traffic | `examples/github-actions-gate.yml` |
| The server | Many endpoints, history, analytics and webhooks | `inferdrift serve` |
| A foreground loop | One endpoint on one computer, no server | `inferdrift watch` |

### A gate for an upgrade of the inference server

1. Record a baseline of the current deployment.
2. Start the new deployment at a different address. Do not send user traffic to it.
3. Do a check of the new deployment against the baseline.
   ```bash
   inferdrift check --base-url http://new-deployment:8000/v1 --strict
   ```
4. If the exit code is 0, send traffic to the new deployment.
5. If the exit code is 1, read the report. Do not send traffic.

### The container image

The repository contains a `Dockerfile`. Build the image:

```bash
docker build -t inferdrift .
docker run --rm -e INFERDRIFT_API_KEY inferdrift run --base-url URL --model NAME
```

## 9.2 Data on disk

### The command line

| Path | Content |
|---|---|
| `inferdrift-baseline.json` | The baseline. It contains no API key. |
| `.inferdrift/runs/<time>-<command>/requests.jsonl` | The evidence |
| `.inferdrift/runs/<time>-<command>/report.json` | The report |

### The server

All paths are in the data directory. The default is `.inferdrift`.

| Path | Content |
|---|---|
| `baselines/<id>.json` | The stored baselines |
| `jobs/<job_id>.json` | The job object with the report |
| `jobs/<job_id>/requests.jsonl` | The evidence of the job |
| `monitors/<id>.json` | The monitor with its history |

inferdrift does not delete old jobs or old evidence. Delete them when the
disk space is necessary.

### The evidence file

Each line is one JSON object for one request.

| Field | Content |
|---|---|
| `tag` | The method and the probe, for example `tools/t07` |
| `ts` | The start time |
| `seconds` | The duration |
| `request` | The full request body |
| `response` | The full reply body, or `null` |
| `error` | The error text, or `null` |

The evidence does not contain the API key. It contains all text that the
endpoint returned. Use the evidence to examine a verdict by hand, and to show
a fault to the operator of the endpoint.

## 9.3 Security

> **WARNING:** The server sends requests to each URL that a client gives it.
> A client can thus make the server call addresses in your internal network.
> Do not make the server available to a network that you do not trust.

- By default the server listens on the local address only.
- To listen on a different address, you must set an access token. Set the
  environment variable `INFERDRIFT_SERVER_TOKEN` before you start the server.
- The token gives full control of the server. Keep it secret.
- The server has no encryption. Put it behind a proxy that supplies TLS.
- API keys stay in memory. inferdrift does not write them to the baseline, the
  evidence, the reports or the monitor files. An automatic test confirms this.
- The option `--exec-code` runs code that the model wrote. Refer to the
  warning in section 3.6.

## 9.4 The cost

The endpoint operator charges the tokens of the probes to your API key. To
control the cost:

1. Select only the methods that you need. `logprob` uses the fewest tokens.
2. Use the method `contract` at a long interval. It sends one very large prompt.
3. Use the method `long_output` at a long interval. It asks for up to 12,288 output tokens for each run.
4. Decrease `--max-rounds` if a result of `inconclusive` is acceptable.

A recommended arrangement for one endpoint in production:

| Interval | Methods |
|---|---|
| Each hour | `params`, `tools`, `logprob`, `fingerprint` |
| Each 6 hours | `long_output`, `capability` |
| Each day | `contract` |

Create one monitor for each line. Each monitor has its own baseline.

## 9.5 Models that reason before they answer

Some models write reasoning text before the answer. The reasoning uses output
tokens. A probe with a small token limit can then stop before the answer
starts.

inferdrift counts the replies that reached the token limit with reasoning
text and no answer. If this number is not zero, the report contains a note.

To prevent this fault, stop the reasoning for the probes. Use the option
`--extra-body`. The correct field depends on the inference server.

| Server | Value of `--extra-body` |
|---|---|
| Ollama and servers that use the OpenAI field | `'{"reasoning_effort": "none"}'` |
| vLLM with a Qwen-type chat template | `'{"chat_template_kwargs": {"enable_thinking": false}}'` |

inferdrift keeps the value in the baseline. A check uses the same value
automatically.

If you cannot stop the reasoning, increase `--answer-max-tokens` and
`--long-max-tokens`. The methods `logprob` and `fingerprint` then examine the
start of the reasoning text. They continue to find a change of weights.

## 9.6 Fault isolation

| Symptom | Possible cause | Action |
|---|---|---|
| The report shows "replies ran out of tokens while the model was still reasoning" | The model reasons before it answers | Refer to section 9.5 |
| `logprob` is skipped: "returned no logprobs" | The endpoint does not supply logprobs, or the first token is reasoning text | Stop the reasoning. If the method stays skipped, use the other methods. |
| `tools` is skipped: "endpoint rejected a request with tools" | The endpoint or the model does not support tools | Remove `tools` from `--checks` |
| A check of an endpoint that did not change gives `fail` on `fingerprint.text` | The endpoint is not deterministic and the baseline has too few runs | Record a baseline with 20 runs or more |
| A check stays `inconclusive` | The decrease is smaller than `--delta`, or the baseline has few runs | Increase `--max-rounds`, or record a baseline with more runs |
| `contract.needle_recalled` fails with an error of the endpoint | The context window is smaller than the claimed value, or the calibration is not accurate | Give the correct value with `--context-window` |
| `check` stops with "probe set" in the message | The baseline came from a different version of the probes | Record a new baseline |
| A monitor shows "Needs its API key" | The server started again | Supply the key. Refer to section 8.6. |
| A monitor shows "Could not learn the baseline" | The endpoint returned errors during the baseline | Read `problem`, correct the cause, then record a new baseline |
| All requests fail with HTTP 401 or 403 | The API key is missing or incorrect | Make sure that the environment variable contains the key |
| Requests fail with HTTP 429 | The rate limit of the endpoint | Decrease `--concurrency` |

## 9.7 When to record a new baseline

Record a new baseline when you change the model, the quantization, or the
chat template on purpose. Also record a new baseline after an upgrade of
inferdrift that changes the probe set.

Do not record a new baseline to remove an alarm before you know its cause.
The new baseline would record the fault as normal behavior.
