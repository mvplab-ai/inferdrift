# 11. How to add a method

A method is a Python class in the directory `src/inferdrift/checks/`. The
class is a subclass of `Check`.

## 11.1 The rules for a method

- A program must give the score. Do not use a language model to give a score.
- Each probe must be fixed. The same probe must go to the endpoint in each run.
- Use `temperature` 0 and the seed in `opts.seed` for probes that give metrics.
- The observations must be data that JSON can contain.

## 11.2 The three functions

| Function | Input | Output |
|---|---|---|
| `collect(client, opts, round_no)` | The client and the options | The observations of one run |
| `build_reference(observations)` | The observations of all baseline runs | The reference data. Omit this function if each probe has a known correct answer. |
| `score(obs, reference, opts)` | The observations of one run and the reference data | An `Outcome` |

An `Outcome` contains:

- `trials`: a list of `Trial(metric, item, passed, detail)`.
- `gates`: a list of `Gate(name, passed, detail)`.
- `skipped`: a text, if the method cannot operate on this endpoint.
- `notes`: a list of texts for the report.

Set `sampled = False` in the class if the method gives only gates. inferdrift
then runs the method one time for each command.

## 11.3 Procedure

1. Create the file `src/inferdrift/checks/<name>.py`.
2. Write the class with `name`, `title` and `description`.
3. Write the function `collect`. Use `client.chat(messages, tag=..., **parameters)`.
   Give each request a `tag` in the form `<method>/<probe>`.
4. Write the function `score`.
5. If the method needs reference data, write the function `build_reference`.
6. Write a function `oracle()` in the same file. It returns a dictionary from
   each prompt to its correct answer. The simulated endpoint uses it.
7. Add the module to the list in the function `_oracle` of `fakeserver.py`.
8. Add an instance of the class to the list `ALL` in `checks/__init__.py`.
9. Add a fault to the simulated endpoint that your method must find.
10. Add a test to `tests/test_e2e.py`. The test must show that the method
    finds the fault and gives no alarm for an endpoint with no fault.
11. Do the tests.
    ```bash
    pytest
    ```

## 11.4 Example

```python
from ..client import Client
from .base import Check, Options, Outcome, Trial

PROMPTS = {"s0": "Reply with the word OK and nothing else."}


def oracle():
    return {PROMPTS["s0"]: "OK"}


class SmokeCheck(Check):
    name = "smoke"
    title = "Smoke test"
    description = "One prompt with one correct answer."

    async def collect(self, client: Client, opts: Options, round_no: int):
        reply = await client.chat(
            [{"role": "user", "content": PROMPTS["s0"]}],
            tag="smoke/s0", temperature=0, seed=opts.seed, max_tokens=8,
        )
        return {"s0": reply.text}

    def score(self, obs, reference, opts: Options) -> Outcome:
        ok = obs["s0"].strip().upper().startswith("OK")
        return Outcome(trials=[Trial("answer", "s0", ok, "" if ok else f"got {obs['s0']!r}")])
```

## 11.5 When to change the probe set number

The constant `PROBE_SET` is in `checks/__init__.py`. Increase it by 1 when a
change makes old baselines incorrect. Examples are a changed prompt and a
changed scoring rule. A new method does not make old baselines incorrect.

After the number changes, each user must record a new baseline. `check` stops
with a clear message if the numbers are different.
