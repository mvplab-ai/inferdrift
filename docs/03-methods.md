# 3. Methods

There are seven methods. You can select a subset with the option `--checks`
(command line), the field `checks` (HTTP API and Python API), or the check
boxes (web interface). The command `inferdrift methods` shows the list.

All methods that give metrics use `temperature` 0 and a fixed `seed`. The
default seed is 1234.

| Name | Type of result | Needs a baseline |
|---|---|---|
| `params` | Gates | No |
| `tools` | Metrics | Yes, for a verdict |
| `logprob` | Metrics | Yes |
| `fingerprint` | Metrics | Yes |
| `long_output` | Metrics | Yes, for a verdict |
| `capability` | Metrics | Yes, for a verdict |
| `contract` | Gates | No |

---

## 3.1 `params`: parameter enforcement

**Purpose.** To find an endpoint that ignores request parameters.

**Probes.** The method sends 17 requests.

| Probe | Requests | Parameters |
|---|---|---|
| Low temperature | 5 | `temperature` 0 |
| High temperature | 5 | `temperature` 1.5 |
| Nucleus | 5 | `temperature` 1.5, `top_p` 0.01 |
| Output limit | 1 | `max_tokens` 16, a prompt that asks for 300 words |
| Stop sequence | 1 | `stop` set to the number 8, a prompt that asks for a count to 20 |

The first three probes use the same prompt. The prompt asks for an invented
name and a one-sentence description.

**Gates.**

| Gate | The gate passes when |
|---|---|
| `temperature_applied` | High temperature gives more different outputs than low temperature, and gives 3 or more different outputs in 5 |
| `top_p_applied` | The nucleus probe gives fewer different outputs than the high temperature probe, and gives 2 or fewer |
| `max_tokens_applied` | The endpoint reports 16 or fewer output tokens, and the output has 32 or fewer words |
| `stop_applied` | The output does not contain the numbers 9 or 10 |

**Notes.** The method examines all generated text. This includes reasoning
text that the endpoint supplies in a separate field. If the endpoint rejects
a probe, the report shows a note and the related gate is absent.

---

## 3.2 `tools`: tool-call integrity

**Purpose.** To find a defective chat template, a defective tool-call parser,
or damage to the ability of the model to call tools.

**Probes.** The method sends 50 requests. Each request contains the same 8
tool definitions. 40 prompts require one specified tool. 10 prompts require
no tool.

The 8 tools are: `get_weather`, `convert_currency`, `create_calendar_event`,
`send_email`, `search_products`, `get_stock_price`, `set_timer` and
`translate_text`. The schemas contain enumerations, patterns, required fields
and a minimum value.

**Metrics.** Each metric gives one trial for each applicable prompt.

| Metric | The trial passes when | Applicable prompts |
|---|---|---|
| `trigger` | The model calls the correct tool, or calls no tool when none is necessary | All 50 |
| `valid_json` | The arguments are a valid JSON object | Prompts where the model called a tool |
| `schema` | The tool name exists and the arguments agree with the schema of the tool | Prompts where the model called a tool |
| `args` | The arguments contain the values that the prompt gave | Prompts where the model called the correct tool and the prompt gives exact values |

**Detection of leaked tool calls.** A defective template can put the tool
call in the text content. If the reply has no tool call and the text contains
a known tool-call marker, the `trigger` trial fails. The failure detail says
"tool call leaked into text content".

**Standalone mode.** In standalone mode two minimum rates apply. `valid_json`
must be 98% or more. `schema` must be 90% or more. The option `--floor`
changes a minimum rate.

**When the endpoint rejects tools.** If the endpoint rejects the first request
with an HTTP 4xx status, the method reports "skipped". If the method operated
at the baseline and is rejected during a check, the check fails.

---

## 3.3 `logprob`: log-probability tracking

**Purpose.** To find a change of model, a change of weights, or quantization.
This method uses the fewest tokens.

**Principle.** The logprobs come directly from the weights of the model. A
small change to the weights changes the logprobs. The visible text can stay
the same.

**Probes.** The method sends 16 requests. Each prompt is very short, for
example `The` or `1 + 1 =`. Each request asks for 1 output token and the
logprobs of the 5 most probable tokens.

**Reference data.** For each prompt, the baseline keeps:

- The mean logprob of each candidate token. A token is included if it occurs
  in half or more of the baseline runs.
- The spread. The spread is the largest distance between one baseline run and
  the mean.
- The most probable token.

The distance is the mean of the absolute logprob differences for the tokens
that the two sets share.

**Metrics.**

| Metric | The trial passes when |
|---|---|
| `shift` | The distance from the baseline mean is not more than the tolerance |
| `top_token` | The most probable token is the same as in the baseline |

The tolerance is 3 times the spread. The minimum tolerance is 0.02.

**Interpretation.**

- `shift` fails and `top_token` passes: the weights are almost the same.
  Quantization or a small weight change is probable.
- Both fail: a different model is probable.

**Source.** The method uses the idea in "Log Probability Tracking of LLM
APIs" (arXiv 2512.03816). That paper uses a permutation test. inferdrift uses
a tolerance for each prompt. This lets the metric use the same sequential
test as the other metrics.

**When the endpoint supplies no logprobs.** The method reports "skipped".

---

## 3.4 `fingerprint`: output fingerprint

**Purpose.** To find a change of model or quantization from the text of the
output and from the logprobs of the output tokens.

**Probes.** The method sends 32 requests. The prompts ask for short text of
different types: sentence completion, lists, code, translation and
explanation. Each request asks for 24 output tokens and the logprobs of the
output tokens.

If the endpoint rejects the logprob request, the method sends all requests
again without logprobs. Then only the `text` metric is available.

**Reference data.** For each prompt, the baseline keeps:

- The most frequent output text of the baseline runs.
- The logprobs of the tokens of that output.
- A tolerance: 3 times the largest distance between baseline runs that gave
  that output. The minimum tolerance is 0.05.

**Metrics.**

| Metric | The trial passes when |
|---|---|
| `text` | The output is the same as the most frequent baseline output |
| `logprob` | The output is the same, and the mean absolute logprob difference is not more than the tolerance |

**Honest endpoints are not fully deterministic.** The same model can give
different text for the same prompt at temperature 0. Batch size and hardware
cause small numerical differences. For this reason the baseline keeps the
pass rate of each prompt. A prompt that changes between baseline runs has a
low baseline rate, and a change in that prompt has little weight.

**Notes in the report.** If the `model` field or the `system_fingerprint`
field of the reply is different from the baseline, the report shows a note.

---

## 3.5 `long_output`: long-output stress

**Purpose.** To find errors that occur only late in a long generation. Errors
in the key-value cache and precision errors can cause this.

**Probes.** The method sends 3 requests.

| Task | Content | Lines |
|---|---|---|
| `multiples` | `n x 7 = result` for n from 1 to 300 | 300 |
| `squares` | `n squared = result` for n from 1 to 200 | 200 |
| `copy` | Copy 100 numbered words in upper case | 100 |

The token limit for each request is 4096. The option `--long-max-tokens`
changes it.

**Metric.** `lines`. Each task is divided into 10 position groups. One trial
is one group. The trial passes when all lines in the group are correct. Thus
one run gives 30 trials.

The failure detail gives the number of incorrect lines in the group and the
first incorrect line. Failures only in the last groups show a fault that
increases with the length of the output.

**Note in the report.** If an output stops at the token limit, the report
shows a note.

---

## 3.6 `capability`: capability canaries

**Purpose.** To find a general decrease in quality.

**Probes.**

| Metric | Number | Task | Scoring |
|---|---|---|---|
| `math` | 20 | Integer arithmetic. The reply must end with `Answer:` and the integer. | The integer is correct |
| `extract` | 10 | Put the 6 fields of an order sentence in a JSON object | All 6 fields are correct |
| `code` | 6 | Write a Python function to a specification | The function passes all unit tests |

The token limit for each request is 2048. The option `--answer-max-tokens`
changes it.

> **WARNING:** The `code` metric runs code that the model wrote on your
> computer. The code runs in a separate Python process with a time limit of
> 10 seconds. This is not a sandbox. Use the option `--exec-code` only in an
> environment that you can discard.

Without `--exec-code`, the method does not send the code prompts.

A small model can have a low pass rate for `math`. That is not a fault. The
baseline keeps the pass rate of each prompt, and the check looks for a
decrease.

---

## 3.7 `contract`: contract checks

**Purpose.** To find a context window that is smaller than the claimed
window, and an output limit that is smaller than the requested limit.

**The context window.** inferdrift must know the claimed context window in
tokens. It reads the value from the route `/models` of the endpoint. vLLM
supplies the field `max_model_len`. If the endpoint does not supply a value,
use the option `--context-window`. Without a value, the method does only the
output limit probe.

**Probes.**

1. **Calibration.** One request with 200 filler lines and `max_tokens` 1. The
   reported number of prompt tokens gives the number of tokens for each line.
2. **Recall.** One prompt of filler lines that fills 93% of the context
   window. Three facts are in the prompt, at 10%, 50% and 90% of the window.
   The prompt asks for the three facts.
3. **Output limit.** One request that asks for an endless list of integers,
   with `max_tokens` set to the option `--max-output`. The default is 1024.

**Gates.**

| Gate | The gate passes when |
|---|---|
| `needle_recalled` | The answer contains all three facts |
| `prompt_not_truncated` | The endpoint reports 85% or more of the tokens that inferdrift sent |
| `max_output_honored` | The reply stops because of the length limit, and has 90% to 100% of the requested tokens |

**Why three positions.** Truncation can remove the start, the middle or the
end of a prompt. One fact at one position finds only one type of truncation.

If the endpoint rejects the 93% prompt, the gate `needle_recalled` fails. The
detail contains the error of the endpoint.

> **CAUTION:** The recall probe sends a very large prompt. For a context
> window of 128,000 tokens, the prompt has approximately 119,000 tokens. Make
> sure that you accept this cost before you select the method.
