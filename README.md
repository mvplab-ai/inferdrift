# inferdrift

Find out when an LLM endpoint stops serving the model it claims to serve.

An endpoint can keep returning `200 OK` while the model behind it gets worse: a
provider switches to a quantized copy, a vLLM upgrade breaks the tool-call
parser, a config change truncates the context window. inferdrift sends a fixed
set of probes to any OpenAI-compatible endpoint, scores them with code (no
LLM judge), and tells you whether the endpoint changed.

It runs with your own endpoint and API key. Nothing is sent anywhere else.

![The inferdrift dashboard: two watched endpoints, one of which got worse](docs/dashboard.png)

**[Watch the 46-second overview](docs/inferdrift-launch.mp4)**

## Does it catch real quantization?

One model served at three precisions on Ollama, each checked against a
baseline of the 16-bit version:

| | 16-bit again | 8-bit | 4-bit |
|---|---|---|---|
| Token probabilities within tolerance | 100% | **0%** | **0%** |
| Same answer to the same prompt | 100% | **76.6%** | **15.6%** |
| Tool arguments match the schema | 97.3% | 97.3% | 91.9% |
| Arithmetic | 45.0% | 45.0% | **30.0%** |
| **Result** | **PASS** | **FAIL** | **FAIL** |

The 8-bit copy answers the task probes exactly as well as full precision, so
a quality benchmark alone would pass it. The probability and fingerprint
methods catch it anyway. Full numbers, method and limits are in
[docs/10-validation.md](docs/10-validation.md); this was one small model
(`qwen3:0.6b`) on one local server, not a hosted provider.

## Install

```bash
pip install git+https://github.com/mvplab-ai/inferdrift     # Python 3.10+
```

## Try it without a model

inferdrift ships a fake endpoint that answers the probes correctly and can be
told to misbehave.

```bash
inferdrift fake --port 8399 &                       # a healthy endpoint
inferdrift baseline --base-url http://127.0.0.1:8399/v1 --model fake-model --runs 5
inferdrift check                                    # exit 0: nothing changed

inferdrift fake --fault quantized --port 8398 &     # the same model, damaged
inferdrift check --base-url http://127.0.0.1:8398/v1    # exit 1, lists what got worse
```

Other faults: `swap`, `broken-tools`, `ignore-params`, `truncate-context`.

## Three ways to compare

| Mode | Command | Use it when |
|---|---|---|
| Saved baseline | `inferdrift baseline`, then `inferdrift check` | You want to know when an endpoint changes. Record the baseline while it is known to be good, then check on a schedule or after every upgrade. |
| Live reference | `inferdrift compare --ref-base-url ...` | You have a second endpoint serving what the first should serve, such as the model maker's own API or a full-precision copy. This is the only mode that can tell you an endpoint was already degraded on day one. |
| No reference | `inferdrift run` | First contact. Runs the checks that carry their own right answers and reports absolute pass rates. |

`check` and `compare` exit `1` when the endpoint is worse, `0` otherwise, and `2`
on errors, so they work as a CI gate or a cron job. Add `--strict` to also fail
when the result is still uncertain after `--max-rounds`.

## Keep watching an endpoint

A monitor records a baseline once, checks on a schedule, keeps the history and
calls a webhook when the endpoint gets worse and again when it recovers (one
alert per change, not per failing check).

```bash
inferdrift serve &                                  # dashboard at http://127.0.0.1:8400

inferdrift monitor add --base-url http://localhost:8000/v1 --model my-model \
    --every 60 --webhook https://hooks.slack.com/services/...
inferdrift monitor list                             # state, share of healthy checks, incidents, history
inferdrift monitor show my-model                    # incidents and each test's trend
```

```
ID                 STATE          HEALTHY  INCIDENTS  LAST CHECK  HISTORY (oldest to newest)
support-bot-llama  Healthy           100%          0  2 s ago     ..............................
agents-kimi        Got worse        55.9%          1  2 s ago     ...............XXXXXXXXXXXXXXX
```

`monitor list` exits `1` when any endpoint is worse than its baseline. Also
`run`, `pause`, `resume`, `rebaseline` and `rm`. The dashboard shows the same
figures: the share of checks that matched the baseline, incidents with their
duration and the tests that broke, and every test's pass rate over time.

Without a server, `inferdrift watch --baseline FILE --every 60 --webhook URL`
runs the same loop in the foreground from a saved baseline.

## Why did it fail?

Every failed check comes with a rule-based diagnosis, with no model involved:

```
Likely cause
  1. The same model is being served with different weights or precision (quantization, a different build, or a fine-tune) (likely)
       logprob.shift: 0.0% now, 100.0% at the baseline
       fingerprint.text: 76.6% now, 100.0% at the baseline
       logprob.top_token: 93.8% now, 100.0% at the baseline: the most likely token is mostly unchanged, so the model is the same family
       Task scores are unchanged, so a quality benchmark alone would not show this. That is typical of mild quantization (for example 8-bit).
       Next: Ask the provider which quantization is served. Compare against a full-precision endpoint with `inferdrift compare`.
```

That is the real output for the 8-bit model above. The rules separate a different model, the same model at another precision, a broken tool-call layer, ignored parameters and a truncated context.

For a written investigation, give the server a command. The dashboard then shows an **Investigate this** button on failed reports, which hands the report and its evidence to that command:

```bash
inferdrift serve --investigate-cmd "sh examples/investigate-with-claude.sh"
```

The command is set by whoever runs the server, never by a request. See [docs/12-diagnosis-and-investigation.md](docs/12-diagnosis-and-investigation.md), including the security notes.

## Methods

Pick any subset with `--checks tools,logprob` (CLI), `"checks": [...]` (API) or
the checkboxes in the UI. `inferdrift methods` lists them.

| Method | What it catches | How |
|---|---|---|
| `params` | Ignored `temperature`, `top_p`, `max_tokens`, `stop` | Sends extreme values and confirms the output changes. Needs no baseline. |
| `tools` | Broken chat templates and parsers, damaged tool use | 50 fixed tool prompts scored for valid JSON, schema match, right tool, right arguments. |
| `logprob` | Model swaps, fine-tunes, requantization | One-token requests; compares the candidate tokens' log-probabilities with the baseline. Cheapest method. |
| `fingerprint` | Model swaps, requantization | Fixed prompts at temperature 0; compares output text and token log-probabilities with the baseline. |
| `long_output` | Errors that appear only late in long generations | Long outputs where every line has a known answer, scored by position. |
| `capability` | General quality drop | Arithmetic, extraction to JSON, and code with unit tests (`--exec-code`). |
| `contract` | Truncated context, silent output caps | Facts placed at 10%, 50% and 90% of the claimed context window; a generation run to the output limit. Needs no baseline. |

`logprob` and half of `fingerprint` need an endpoint that returns logprobs. On
endpoints that do not, they are reported as skipped and the other methods still run.

## How a verdict is reached

Every sampled metric is reduced to pass/fail trials per prompt. The baseline
stores each prompt's own pass rate, so a prompt the model always got wrong, or
one whose output flips between runs, does not count against the endpoint.

`check` then runs a sequential probability ratio test per metric: it keeps
sampling until it can say "same as the baseline" or "worse by at least
`--delta`" (default 10 points) with a false-alarm rate of `--alpha` (default 1%)
per metric, or until `--max-rounds`.

Every request and response is written to `.inferdrift/runs/<time>/requests.jsonl`,
so any verdict can be checked by hand. API keys are never written to disk.

## Python API

```python
import inferdrift

target = inferdrift.Endpoint("http://localhost:8000/v1", "my-model", api_key="...")

data, _ = inferdrift.baseline(target, runs=20)        # save `data` as JSON
report = inferdrift.check(data, target)
report = inferdrift.compare(target, inferdrift.Endpoint(ref_url, "my-model"))
report = inferdrift.run(target, checks=["params", "tools"])

print(report.status)        # pass, fail, inconclusive or error
```

Each function has an async twin: `abaseline`, `acheck`, `acompare`, `arun`.

## Web UI and HTTP API

```bash
inferdrift serve            # http://127.0.0.1:8400
```

The UI starts any of the three modes, lets you pick methods, and shows the
report. The same server exposes the API:

```bash
curl -X POST localhost:8400/v1/baselines -d '{
  "id": "prod", "runs": 20,
  "endpoint": {"base_url": "http://localhost:8000/v1", "model": "my-model", "api_key_env": "MY_KEY"}
}'                                                  # -> {"job_id": "..."}
curl -X POST localhost:8400/v1/checks -d '{"baseline_id": "prod", "checks": ["tools", "logprob"]}'
curl localhost:8400/v1/jobs/<job_id>                # status, progress, report
```

Also `POST /v1/compare`, `POST /v1/runs`, `GET /v1/baselines`, `GET /v1/methods`,
and `/v1/monitors` (create, list, `run`, `pause`, `resume`, `rebaseline`, delete).
Each monitor carries a `stats` object with the analytics the dashboard shows.

A monitor needs the endpoint's API key for every scheduled check. Pass
`api_key_env` to have the server read it from its own environment, or pass
`api_key` to hold it in memory only; after a restart the monitor then waits
until you supply the key again.

The server calls whatever URL a request names, so it listens on localhost only
by default. To expose it, set `INFERDRIFT_SERVER_TOKEN`; clients then send
`Authorization: Bearer <token>`.

## Limits

- **A baseline records whatever was there.** If the endpoint was already
  quantized when you recorded it, that becomes normal. Use `compare` against a
  trusted endpoint to rule this out.
- **Not adversarial.** The probes are fixed and public. They catch bugs,
  misconfiguration and silent changes, not a provider who detects audit traffic
  and answers it differently.
- **Reasoning models** spend tokens on hidden reasoning before answering.
  Turn reasoning off for monitoring with `--extra-body`, for example
  `--extra-body '{"reasoning_effort": "none"}'` (Ollama, OpenAI-style) or
  `'{"chat_template_kwargs": {"enable_thinking": false}}'` (vLLM with Qwen-style
  templates). The fields are stored in the baseline and reused by `check`. If
  replies still run out of tokens mid-reasoning, the report says so.
- **`--exec-code` runs model-written code** in a subprocess on your machine. It
  is not a sandbox.
- The sequential test treats trials as independent. Results on a handful of
  trials should be read with that in mind.

## Research this builds on

- [Log Probability Tracking of LLM APIs](https://arxiv.org/abs/2512.03816): the `logprob` method. The paper uses a permutation test; inferdrift uses a per-prompt tolerance learned from the baseline so the metric fits the same sequential test as the others.
- [DiFR: Inference Verification Despite Nondeterminism](https://arxiv.org/abs/2511.20621): fixed-seed token comparison against a reference, and the observation that honest endpoints are not bit-identical.
- [Model Equality Testing](https://arxiv.org/abs/2410.20247): two-sample testing of an API against a reference. Not implemented yet; it is the planned fallback for endpoints without logprobs.
- [Are You Getting What You Pay For?](https://arxiv.org/abs/2504.04715): what each detection method can and cannot catch.
- [K2 Vendor Verifier](https://github.com/MoonshotAI/K2-Vendor-Verifier): tool-call trigger and schema accuracy across providers.

## Documentation

The [docs](docs/README.md) cover every method, the statistics, the CLI, HTTP
and Python references, monitors and alerts, operation and fault isolation.
They are written to the ASD-STE100 (Simplified Technical English) rules.

## Development

```bash
pip install -e ".[dev]"
pytest
```

The tests run every method against the fake endpoint in each fault mode. See
[docs/11-add-a-method.md](docs/11-add-a-method.md) for how to add a method.

## Licence

Apache 2.0.
