# 1. Concepts

## 1.1 The problem

An endpoint can supply correct HTTP replies while the model behind it becomes
worse. These are the usual causes:

- The operator replaces the model with a quantized copy.
- The operator replaces the model with a different model that has the same name.
- A new version of the inference server changes the chat template or the tool-call parser.
- A configuration change decreases the context window or the output limit.
- The endpoint ignores a request parameter, for example `temperature`.

Latency monitors and uptime monitors do not find these faults. The endpoint
continues to answer. Only the content of the answer changes.

## 1.2 The solution

inferdrift sends a fixed set of probes to the endpoint. Each probe has a
result that a program can examine. No language model gives a score to the
answers. A language model that gives scores can also change, and then you
cannot know which side changed.

inferdrift compares the results with a reference. There are three types of
reference. Each type gives one mode of operation.

## 1.3 The three modes

| Mode | Reference | Command | Use |
|---|---|---|---|
| Baseline mode | A baseline of the same endpoint | `baseline`, then `check` | To find a change after a known good time |
| Reference mode | A second endpoint that you trust | `compare` | To find a fault that was there before the first check |
| Standalone mode | No reference | `run` | To find faults that have a known correct answer |

### Baseline mode

1. You record a baseline while the endpoint operates correctly.
2. You do a check at regular intervals, or after each change to the system.
3. inferdrift tells you if the endpoint is worse than the baseline.

Baseline mode cannot find a fault that was there when you recorded the
baseline. The baseline records that fault as normal behavior.

### Reference mode

inferdrift records a temporary baseline from the reference. Then it does a
check of the target against that baseline. Use the API of the organization
that made the model, or a full-precision copy that you operate.

Reference mode is the only mode that can show that an endpoint was degraded
before the first check.

### Standalone mode

inferdrift does one run. It reports each gate and the pass rate of each
metric. It does not compare the pass rates with a reference. Use this mode
for a first examination of an endpoint.

## 1.4 Gates and metrics

A method gives results of two types.

- A **gate** is a fact that is true or false without a baseline. An example
  is "the endpoint applies the `max_tokens` parameter".
- A **metric** is a pass rate that inferdrift compares with the baseline. An
  example is "the tool arguments agree with the schema".

Refer to [3. Methods](03-methods.md) for the gates and metrics of each method.

## 1.5 The results of a check

A check has one of four results.

| Result | Meaning | Exit code |
|---|---|---|
| `pass` | No metric is worse than the baseline. No new gate failed. | 0 |
| `fail` | One or more metrics are worse, or one or more new gates failed. | 1 |
| `inconclusive` | The evidence is not sufficient after the maximum number of rounds. | 0 (1 with `--strict`) |
| `error` | One or more methods could not complete. | 2 |

## 1.6 Limits

Read these limits before you use the results.

- inferdrift finds changes and faults. It does not measure which of two
  different models is better.
- The probes are fixed and public. An operator who identifies the probes can
  give them correct answers and degrade other requests. inferdrift does not
  protect against this.
- Two methods use logprobs. Some endpoints do not supply logprobs. Then
  inferdrift skips those parts and reports that fact.
- A model that reasons before it answers uses output tokens for the
  reasoning. Refer to [9. Operation](09-operation.md), section 9.5.
