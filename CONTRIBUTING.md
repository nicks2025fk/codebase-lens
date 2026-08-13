# Contributing

Keep the runtime dependency-free and preserve the evidence contract: every dependency or code fact exposed to users needs a repository-relative path, a positive line number where applicable, and an explicit confidence level.

Before opening a change:

```bash
python3 -m unittest discover -s tests -v
python3 -m compileall -q src tests
```

Use synthetic repositories in tests. Never commit private source code, credentials, tokens, cookies, proxy configuration, model weights, or generated indexes from real repositories.
