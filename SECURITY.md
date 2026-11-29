# Security

## Reporting a vulnerability

Please report security problems privately through GitHub's "Report a
vulnerability" button on this repository's Security tab, not in a public issue.

## Things to know before deploying

- `inferdrift serve` calls whatever endpoint URL and webhook URL a request
  names. It listens on localhost only unless `INFERDRIFT_SERVER_TOKEN` is set.
  Do not expose it to an untrusted network even with a token.
- API keys are sent to the endpoint being checked and are never written to
  disk. Request and response bodies are written to the evidence log, so treat
  that directory as sensitive if your endpoint returns private data.
- `--exec-code` runs model-written code in a subprocess. It is not a sandbox.
  Leave it off unless you trust the endpoint or run inferdrift in a throwaway
  container.
