# inferdrift documentation

This documentation follows the writing rules of ASD-STE100 (Simplified
Technical English). The sentences are short. Each sentence gives one item of
information. Each term has one meaning. A certified STE checker did not
examine this text.

## Contents

| Document | Subject |
|---|---|
| [1. Concepts](01-concepts.md) | What inferdrift does and the terms that it uses |
| [2. Installation and first check](02-install-and-first-check.md) | How to install the tool and do a first check |
| [3. Methods](03-methods.md) | The seven methods, the requests that they send, and their scores |
| [4. Verdicts and statistics](04-verdicts-and-statistics.md) | How inferdrift makes a decision from the scores |
| [5. Command line reference](05-cli-reference.md) | All commands and all options |
| [6. HTTP API reference](06-http-api-reference.md) | All routes, request bodies and replies |
| [7. Python API reference](07-python-api-reference.md) | Functions and data types |
| [8. Monitors, analytics and alerts](08-monitors-analytics-alerts.md) | Scheduled checks, incidents, and webhooks |
| [9. Operation](09-operation.md) | Deployment, security, data on disk, and fault isolation |
| [10. Validation](10-validation.md) | The tests that were done and their results |
| [11. How to add a method](11-add-a-method.md) | The procedure to write a new method |
| [12. Diagnosis and investigation](12-diagnosis-and-investigation.md) | Why a check failed: the rule-based diagnosis, and the optional investigator command |
| [Recorded output](results/README.md) | The output of the validation commands, and a program that compares it with the documents |

## Glossary

Each term in this list has only this meaning in the documentation.

| Term | Meaning |
|---|---|
| Endpoint | An HTTP service that accepts OpenAI-compatible chat completion requests. |
| Target | The endpoint that you examine. |
| Reference | A second endpoint that you trust. It supplies the model that the target must supply. |
| Probe | One fixed request that inferdrift sends to an endpoint. |
| Method | A group of probes with one scoring procedure. There are seven methods. |
| Run | One pass through all the probes of the selected methods. |
| Round | One run that occurs during a check. A check can have many rounds. |
| Baseline | A record of the behavior of an endpoint at a known good time. |
| Check | A comparison of an endpoint with a baseline. |
| Trial | One pass or fail result for one probe and one metric. |
| Metric | A named property that a method measures. An example is `tools.schema`. |
| Gate | A pass or fail fact that does not need a baseline. |
| Verdict | The decision for one metric: `ok`, `degraded`, or `inconclusive`. |
| Monitor | A stored instruction to do a check of one endpoint on a schedule. |
| Incident | A continuous sequence of failed checks for one monitor. |
| Evidence | The file that contains each request and each reply of a run. |
| Logprob | The natural logarithm of the probability that the model gives to a token. |
| Quantization | A decrease in the numerical precision of the weights of a model. |
