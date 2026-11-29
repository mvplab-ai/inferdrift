# Contributing

## Set up

```bash
pip install -e ".[dev]"
pytest
```

## Adding a method

A method is a subclass of `Check` in `src/inferdrift/checks/`.

1. `collect(client, opts, round_no)` calls the endpoint and returns
   JSON-serialisable observations.
2. `build_reference(observations)` turns all baseline rounds into whatever
   later runs are compared with. Skip it if the method carries its own answers.
3. `score(obs, reference, opts)` returns an `Outcome`: pass/fail `Trial`s for
   metrics judged against the baseline, or `Gate`s for facts that need no
   baseline. Set `sampled = False` for gate-only methods.
4. Add an `oracle()` function mapping each prompt to its correct answer, and
   register the module in `fakeserver.py`, so the fake endpoint can answer it.
5. Add the method to `ALL` in `checks/__init__.py`, and a fault to the fake
   endpoint plus a test showing the method catches it.

Scoring must be done by code with known answers. No LLM judges: a judge can
drift too, and then nobody can tell which side moved.

If you change prompts or scoring so that old baselines are no longer
comparable, bump `PROBE_SET` in `checks/__init__.py`.

## Reporting a problem with an endpoint

inferdrift writes every request and response to `requests.jsonl`. Remove
anything private, then attach the relevant lines to the issue.
