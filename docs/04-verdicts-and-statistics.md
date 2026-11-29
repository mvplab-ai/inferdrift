# 4. Verdicts and statistics

This chapter gives the exact procedure that changes trials into a verdict.
The code is in `src/inferdrift/stats.py` and `src/inferdrift/runner.py`.

## 4.1 The data in a baseline

To record a baseline, inferdrift does the selected methods N times. The
default for N is 20. Then it calculates two items for each method.

1. **Reference data.** This is the data that later runs are compared with.
   Examples are the most frequent output of each prompt and the logprob
   tolerance. Methods with a known correct answer have no reference data.
2. **Baseline rates.** inferdrift gives a score to each baseline run with the
   reference data. For each metric and each probe it keeps two integers: the
   number of passes and the number of trials.

The baseline file is JSON. It contains no API key. It contains the endpoint
URL, the model name, the options, the reference data and the baseline rates.

## 4.2 The rate of one probe

For a probe with k passes in n baseline trials, the baseline rate is:

```
p0 = (k + 0.5) / (n + 1)
```

The added terms prevent a rate of exactly 0 or exactly 1. With a rate of
exactly 1, one failure would be infinite evidence.

The result depends on the number of baseline runs:

| Baseline runs | p0 for a probe that always passed |
|---|---|
| 3 | 0.875 |
| 5 | 0.917 |
| 20 | 0.976 |

A baseline with few runs is thus less sensitive. With 3 runs, a decrease to
88% is not different from the baseline. Use 20 runs for an endpoint in
production.

## 4.3 The test

inferdrift uses the sequential probability ratio test of Wald. There is one
test for each metric. The test compares two hypotheses.

- **H0:** each probe passes at its baseline rate p0.
- **H1:** each probe passes at the lower rate p1.

```
p1 = max(p0 - delta, p0 / 2)
```

`delta` is the smallest decrease that you want to find. The default is 0.10.
The second term prevents a negative rate for probes with a low baseline rate.
The value of p0 and p1 is always between 0.001 and 0.999.

Each trial adds to the log likelihood ratio (LLR):

```
pass:  LLR = LLR + ln(p1 / p0)
fail:  LLR = LLR + ln((1 - p1) / (1 - p0))
```

The test has two limits:

```
upper = ln((1 - beta) / alpha)
lower = ln(beta / (1 - alpha))
```

| Symbol | Meaning | Default | Option |
|---|---|---|---|
| `alpha` | The probability of a false alarm for one metric | 0.01 | `--alpha` |
| `beta` | The probability that a decrease of `delta` is not found | 0.05 | `--beta` |
| `delta` | The smallest decrease in pass rate that causes an alarm | 0.10 | `--delta` |

With the default values, `upper` is 4.55 and `lower` is -2.99.

## 4.4 The decision

inferdrift adds all trials of one round. Then it compares the LLR with the
limits.

| Condition | Verdict |
|---|---|
| LLR is `upper` or more | `degraded` |
| LLR is `lower` or less | `ok` |
| LLR is between the limits | `inconclusive`. inferdrift does one more round. |

A verdict of `degraded` or `ok` is final. The check stops when all metrics
have a final verdict, or after `--max-rounds` rounds. The default is 5.

**Why the comparison occurs after a full round.** The probes run in a fixed
sequence. If the comparison occurred after each trial, the first probes could
give a verdict before the last probes had an effect. A fault that touches
only the last probes would then be hidden.

## 4.5 A worked example

A metric has 50 probes. All probes passed in a baseline of 20 runs. Thus p0
is 0.976 and p1 is 0.876.

- One pass adds ln(0.876 / 0.976) = -0.108.
- One failure adds ln(0.124 / 0.024) = +1.64.

**No fault.** 50 passes give an LLR of -5.4. This is less than -2.99. The
verdict is `ok` after one round.

**A fault that makes 20% of the trials fail.** 40 passes and 10 failures give
an LLR of -4.3 + 16.4 = +12.1. This is more than 4.55. The verdict is
`degraded` after one round.

## 4.6 Probes that the baseline did not pass

A probe that passed zero times in the baseline is not part of the test. Such
a probe cannot become worse, and thus it gives no evidence. The report
continues to include the probe in the pass rates that it shows.

A probe that passed in some baseline runs is part of the test with its own
low rate. A failure of that probe has little weight.

This is the reason that a small model with a low `math` rate can use the same
check as a large model. In the validation tests, a model with a `math` rate
of 45% gave the verdict `ok` against its own baseline.

## 4.7 Gates

A gate has no statistical test. inferdrift examines each gate one time for
each command. A check fails if a gate fails, with one exception. If the same
gate also failed when the baseline was recorded, the report shows "also
failed at baseline" and the gate does not make the check fail.

## 4.8 Minimum rates

A minimum rate ("floor") is an absolute limit for the pass rate of one
metric. The option is `--floor METRIC=RATE`, for example
`--floor tools.schema=0.95`. A metric below its minimum rate has the status
`below_floor`, and the check fails.

Standalone mode has two default minimum rates. Refer to section 3.2.

## 4.9 Limits of the statistics

- The test assumes that the trials are independent. Trials in one round are
  not fully independent, because one fault can change many probes together.
  The test can thus reach a verdict faster than the theory permits.
- There is one test for each metric, and each test has its own `alpha`. A
  check with 12 metrics has a larger total probability of a false alarm than
  0.01.
- The baseline rates of the methods `logprob` and `fingerprint` come from the
  same runs that give the reference data. These rates are thus a small
  quantity too high.
- The tolerance for logprobs is 3 times the spread of the baseline. An
  endpoint with noise that the baseline did not show can exceed this
  tolerance. Use more baseline runs if this occurs.
