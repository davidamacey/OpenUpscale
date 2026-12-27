# Contributing

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/pre-commit install
(cd frontend && npm ci)   # svelte-check runs at push
.venv/bin/pytest
```

The hooks also need [hadolint](https://github.com/hadolint/hadolint) 2.17.0 on `PATH`. The migration tests
(`tests/db`) start a throwaway PostgreSQL with Docker and are skipped without it.

Conventional commits, merge commits (no squash), never `--no-verify`.
