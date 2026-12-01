# 10. Validation

This chapter records the tests that were done and their results. It also
records the tests that were not done.

## 10.1 Automatic tests

The repository contains 30 automatic tests. They use the simulated endpoint.
They pass on Python 3.10 and Python 3.12.

| Test subject | Result |
|---|---|
| An endpoint with no fault gives `pass` | Passed |
| The fault `quantized` is found by `fingerprint`, `logprob`, `long_output` and `capability` | Passed |
| The fault `swap` is found | Passed |
| The fault `broken-tools` is found by `tools` and by no other method | Passed |
| The fault `ignore-params` is found by `params` | Passed |
| The fault `truncate-context` is found by `contract` | Passed |
| The false alarm rate of the sequential test is low in 400 simulations | Passed |
| A model with a constant pass rate of 45% gives `pass` against its own baseline | Passed |
| Reference mode finds a degraded target | Passed |
| The API key is not in any file that inferdrift writes | Passed |
| A monitor sends one `degraded` alert and one `recovered` alert | Passed |
| The numbers in the documents agree with the recorded output | Passed |
| The diagnosis names the correct cause first for each simulated fault, and gives no cause for an endpoint with no fault | Passed |
| The investigator command receives the report, cannot be set by a request, and a failure of the command is reported | Passed |

The simulated faults are not real quantization. They show that the code
operates. Section 10.2 gives the results with real models.

## 10.2 Tests with real quantization

**Date:** 2026-11-28.

**Arrangement.** One model at three precisions, on one computer, with Ollama
0.40.17 as the inference server.

| Name | Precision |
|---|---|
| `qwen3:0.6b-fp16` | 16-bit floating point (the reference) |
| `qwen3:0.6b-q8_0` | 8-bit quantization |
| `qwen3:0.6b-q4_K_M` | 4-bit quantization |

**Procedure.**

1. A baseline of 5 runs was recorded from the 16-bit model.
2. A check of each of the three models was done against that baseline.

The methods were `tools`, `logprob`, `fingerprint` and `capability`.
Reasoning was stopped with `--extra-body '{"reasoning_effort": "none"}'`.

**Results.** The table shows the pass rate of each metric.

| Metric | Baseline (16-bit) | 16-bit again | 8-bit | 4-bit |
|---|---|---|---|---|
| `tools.trigger` | 94.0% | 94.0% | 94.0% | 98.0% |
| `tools.valid_json` | 100% | 100% | 100% | 100% |
| `tools.schema` | 97.3% | 97.3% | 97.3% | 91.9% |
| `tools.args` | 83.3% | 83.3% | 83.3% | 77.8% |
| `logprob.top_token` | 100% | 100% | 93.8% | 81.2% |
| `logprob.shift` | 100% | 100% | **0%** | **0%** |
| `fingerprint.text` | 100% | 100% | **76.6%** | **15.6%** |
| `fingerprint.logprob` | 100% | 100% | 100% | **40.0%** |
| `capability.math` | 45.0% | 45.0% | 45.0% | **30.0%** |
| `capability.extract` | 100% | 100% | 100% | 100% |
| **Result** | | **PASS** | **FAIL** | **FAIL** |
| Requests | 640 | 204 | 328 | 466 |

Bold type shows a verdict of `degraded`.

**Observations.**

- The 16-bit model gave `pass` against its own baseline. There was no false alarm.
- The 8-bit model gave `fail`. Only the methods `logprob` and `fingerprint`
  found it. The pass rates of `tools` and `capability` were the same as for
  the 16-bit model. A test of answer quality alone does not find 8-bit
  quantization of this model.
- For the 8-bit model, the logprob shift was 0.05 to 0.11. The tolerance was 0.02.
- For the 4-bit model, the logprob shift was 0.33 to 1.27. The arithmetic
  pass rate also decreased, from 45% to 30%.
- In each quantized model, `logprob.shift` failed for all 16 prompts.

**Note about versions.** The first check of the 16-bit model gave
`INCONCLUSIVE`, not `PASS`. All pass rates were equal to the baseline, but the
test could not make a decision for `capability.math` in 5 rounds (264
requests). The cause was the probes that the model did not pass at the
baseline. The change of section 4.6 corrected this. The 16-bit column of the
table shows the check after the change (204 requests, 3 rounds).

The 8-bit check and the 4-bit check were done before the change. With the
earlier version, `capability.math` for the 8-bit model had the verdict
`inconclusive`. The pass rates in the table do not depend on the change.

**Recorded output.** The directory [`results`](results/README.md) contains the
output of each command of this section, and the output of the first 16-bit
check. The program `docs/results/verify.py` compares each number in the table
with that output. On 2026-11-29 the comparison examined 59 numbers. All
numbers agreed.

**Repeat of the test.** On 2026-11-29 the check of the 16-bit model and the
check of the 4-bit model were done again with the methods `logprob`,
`fingerprint` and `capability`. The results were the same: `PASS` for the
16-bit model, and `FAIL` for the 4-bit model with the same pass rates.

## 10.3 Other tests with real models

| Test | Result |
|---|---|
| `qwen3:8b`: a baseline of 3 runs, then a check of the same model | `pass` on all 10 metrics and all 4 `params` gates |
| The `qwen3:8b` baseline against a different model (`inkling-2-mini`) | `fail` on `logprob.top_token`, `logprob.shift` and `fingerprint.text`, in 48 requests |
| `qwen3:8b` with reasoning not stopped | All answers were empty. This caused the option `--extra-body` and the note of section 9.5. |

## 10.4 Tests that were not done

Read these limits before you rely on the results.

- No test was done on an endpoint of a commercial operator. All real tests
  used one local inference server. That server gave the same output for the
  same request each time. An endpoint with numerical noise was not tested.
- The tests used one model family. The size of the logprob shift for other
  models is not known.
- The methods `long_output` and `contract` were tested only with the simulated endpoint.
- No test was done with vLLM or SGLang.
- A monitor was not operated for a long period against a real endpoint.
- The quantized models came from the same publisher as the reference. A
  different quantization procedure can give different results.

## 10.5 How to do the quantization test again

1. Install Ollama and get the three models.
   ```bash
   for t in fp16 q8_0 q4_K_M; do ollama pull qwen3:0.6b-$t; done
   ```
2. Record the baseline.
   ```bash
   inferdrift baseline --base-url http://localhost:11434/v1 --model qwen3:0.6b-fp16 \
     --extra-body '{"reasoning_effort": "none"}' --runs 5 \
     --checks tools,logprob,fingerprint,capability -o fp16.json
   ```
3. Do the three checks.
   ```bash
   for t in fp16 q8_0 q4_K_M; do
     inferdrift check --baseline fp16.json --model qwen3:0.6b-$t \
       --checks tools,logprob,fingerprint,capability
   done
   ```
