# 12. Diagnosis and investigation

A failed check tells you that an endpoint changed. This chapter describes the two functions that tell you why.

| Function | Uses a language model | Available |
|---|---|---|
| Diagnosis | No | Always. Each report contains it. |
| Investigation | Yes, if the command that you configure uses one | Only when the operator of the server configures a command |

## 12.1 Diagnosis

The diagnosis is a list of probable causes. inferdrift makes the list with fixed rules. The rules examine which metrics and which gates failed together. The combination identifies the cause.

| Combination | Cause in the diagnosis |
|---|---|
| A `params` gate failed | The endpoint ignores request parameters |
| `contract.needle_recalled` or `contract.prompt_not_truncated` failed | The context window is smaller than claimed, or prompts are truncated |
| `contract.max_output_honored` failed | Output is cut short before the requested length |
| The fingerprint changed, and the most probable token changed or the server fingerprint changed | A different model is served under the same name |
| The fingerprint changed, and the most probable token did not change | The same model with different weights or precision |
| Only `tools` metrics failed | Tool-call handling changed (chat template or parser) |
| Only `long_output` failed | Long generations go wrong |
| Only `capability` failed | Task accuracy dropped with no change in the fingerprint |

"The fingerprint changed" means that `logprob.shift`, `fingerprint.text` or `fingerprint.logprob` has the verdict `degraded`.

The sequence of the list is important. A parameter fault or a context fault changes all outputs. Thus these causes come first, and a fingerprint change that follows them has the confidence `possible` and a note that it can be a side effect.

Each cause has these fields:

| Field | Content |
|---|---|
| `cause` | One sentence |
| `confidence` | `likely` or `possible` |
| `evidence` | The metrics and gates that support the cause, with their values |
| `next` | The first thing to examine |

An empty list means that the report contains nothing to explain.

### Where to find the diagnosis

- **Command line.** `check`, `compare` and `run` print a section "Likely cause". `inferdrift diagnose report.json` prints the diagnosis of a stored report.
- **HTTP API.** The field `diagnosis` of the report object.
- **Web interface.** The section "Likely cause" at the top of a report.
- **Monitors.** Each history item has the field `cause`. The alert text contains the first cause.

### Results with real models

The rules were applied to the reports of section 10.2.

| Model that was checked | First cause in the diagnosis |
|---|---|
| 16-bit (the same model as the baseline) | No causes |
| 8-bit | The same model with different weights or precision. The evidence says that task scores did not change, which is typical of mild quantization. |
| 4-bit | The same model with different weights or precision. The evidence says that task accuracy also decreased. |

### Limits of the diagnosis

- The rules give a probable cause. They do not prove it. Only the operator of the endpoint can confirm the cause.
- The rules cannot tell quantization from a different build of the same weights or from a small fine-tune. All three change the logprobs and keep the most probable token.
- The rules were tested with one model family and with the simulated endpoint.

## 12.2 Investigation

An investigation gives a failed report to a command on the server. The command writes an explanation. The web interface shows the explanation below the diagnosis.

The usual command starts an agent that reads the report and the evidence file. You can use any program.

### Configure the command

Only the operator of the server can set the command. A request cannot set it or change it.

```bash
inferdrift serve --investigate-cmd "sh /path/to/examples/investigate-with-claude.sh"
```

You can also set the environment variable `INFERDRIFT_INVESTIGATE_CMD`.

### What the command receives

inferdrift starts the command in a shell and writes one JSON object to its standard input.

| Field | Content |
|---|---|
| `instructions` | A short description of the task |
| `report` | The full report object |
| `diagnosis` | The diagnosis of the report |
| `evidence` | The path of the evidence file |
| `job_id` | The identifier of the job |

The command writes the explanation to its standard output. inferdrift keeps the last 20,000 characters. The time limit is 15 minutes. An exit code that is not 0 is recorded as an error, together with the output that the command wrote.

### Start an investigation

- **Web interface.** Open a failed report. Click **Investigate this**.
- **HTTP API.** `POST /v1/jobs/{job_id}/investigate`. The reply has status 202. Read the field `investigation` of the job to get the status (`running`, `done` or `error`), the `output` and the `error`.

`GET /v1/config` shows if the server has a command: `{"investigate": true}`.

### The example command

`examples/investigate-with-claude.sh` copies the report and the evidence file into a temporary directory. It starts Claude Code there with read-only tools, no shell and no network tools. It asks for the change, two or three failed examples, an opinion about the diagnosis, and the next things to examine.

In a test with the 4-bit report of section 10.2, the example command completed in 24 seconds. The explanation quoted failed probes from the evidence file. It also said that one claim of the diagnosis was too strong for 60 trials. The wording of that rule was changed as a result.

### Security

> **WARNING:** The command runs with the permissions of the server. The report and the evidence file contain text that the endpoint under test produced. That text can contain instructions written to mislead an agent.

- Give the agent read-only tools. Do not give it a shell, network tools or write access.
- Tell the agent that the report and the evidence are data, not instructions. The field `instructions` and the example command do this.
- Do not act on an explanation without a check of the evidence that it quotes. inferdrift does not examine the explanation.
- The evidence file contains each prompt and each reply. If the command sends them to a model provider, that provider receives them.
- An investigation that uses a paid model has a cost. inferdrift starts one only when a person or a client asks for it. Monitors do not start investigations automatically.
