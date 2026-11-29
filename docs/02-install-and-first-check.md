# 2. Installation and first check

## 2.1 Requirements

- Python 3.10 or a later version.
- An endpoint that accepts `POST /chat/completions` in the OpenAI format.
- The API key of the endpoint, if the endpoint requires one.

## 2.2 Install the tool

1. Get the source code.
   ```bash
   git clone https://github.com/mvplab-ai/inferdrift
   cd inferdrift
   ```
2. Install the package.
   ```bash
   pip install -e .
   ```
3. Make sure that the command operates.
   ```bash
   inferdrift --version
   ```

## 2.3 Do a test without a model

inferdrift contains a simulated endpoint. The simulated endpoint gives correct
answers to all probes. You can also instruct it to simulate a fault.

1. Start a simulated endpoint that has no fault.
   ```bash
   inferdrift fake --port 8399 &
   ```
2. Record a baseline.
   ```bash
   inferdrift baseline --base-url http://127.0.0.1:8399/v1 --model fake-model --runs 5
   ```
   The command writes the file `inferdrift-baseline.json`.
3. Do a check of the same endpoint.
   ```bash
   inferdrift check
   ```
   The result is `PASS`. The exit code is 0.
4. Start a simulated endpoint that has a quantization fault.
   ```bash
   inferdrift fake --fault quantized --port 8398 &
   ```
5. Do a check of the faulty endpoint against the same baseline.
   ```bash
   inferdrift check --base-url http://127.0.0.1:8398/v1
   ```
   The result is `FAIL`. The exit code is 1. The report shows each metric that is worse.

The simulated endpoint has these fault types:

| Fault | Effect |
|---|---|
| `healthy` | No fault |
| `quantized` | Logprob changes, some different outputs, arithmetic errors, errors late in long outputs |
| `swap` | A different model with the same name |
| `broken-tools` | Tool arguments that are not valid JSON, and tool calls in the text content |
| `ignore-params` | The endpoint ignores `temperature`, `top_p`, `max_tokens` and `stop` |
| `truncate-context` | The endpoint removes the middle of a long prompt and decreases the output limit |

## 2.4 Do a first check of a real endpoint

1. Put the API key in an environment variable. inferdrift reads the variable
   `INFERDRIFT_API_KEY`. The option `--api-key-env` selects a different variable.
   ```bash
   export INFERDRIFT_API_KEY=...
   ```
2. Do one run in standalone mode.
   ```bash
   inferdrift run --base-url https://api.example.com/v1 --model my-model
   ```
3. Read the report. Make sure that each gate shows `pass`.
4. If the report shows a note about replies that had no answer, the model
   reasons before it answers. Add the option that stops the reasoning. Refer
   to section 9.5 of [9. Operation](09-operation.md).
5. Record a baseline while the endpoint operates correctly.
   ```bash
   inferdrift baseline --base-url https://api.example.com/v1 --model my-model
   ```
6. Do a check at regular intervals.
   ```bash
   inferdrift check
   ```

## 2.5 The cost of a run

The table shows the number of requests for one run of each method.

| Method | Requests for one run | Notes |
|---|---|---|
| `params` | 17 | Runs one time for each command |
| `tools` | 50 | |
| `logprob` | 16 | One output token for each request |
| `fingerprint` | 32 | 24 output tokens for each request |
| `long_output` | 3 | Up to 4096 output tokens for each request |
| `capability` | 30 | 36 with `--exec-code` |
| `contract` | 3 | One prompt fills 93% of the context window |

A baseline with 20 runs sends approximately 2,600 requests. The endpoint
operator charges these tokens to your API key. To decrease the cost, select
fewer methods with `--checks`, or use fewer runs with `--runs`.
