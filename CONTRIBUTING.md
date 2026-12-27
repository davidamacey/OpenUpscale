# Contributing

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/pre-commit install
(cd frontend && npm ci)   # again whenever package-lock.json changes: the hooks use it
(cd docs-site && npm ci)  # the same, for the docs site
.venv/bin/pytest
```

The hooks also need [hadolint](https://github.com/hadolint/hadolint) 2.17.0 on `PATH`. The migration tests
(`tests/db`) start a throwaway PostgreSQL with Docker and are skipped without it.

The frontend's checks run at commit and merge, its build at merge. A merge that changes what the images are made of
also builds and starts them (`scripts/build_images.sh --check`), without touching those of the running app. After a change to `backend/openapi.json` run
`npm --prefix frontend run types` in the same commit.

Until the repository has a remote, nothing is pushed and no CI runs: a merge into `main` counts as done only after
`.venv/bin/pytest` and `.venv/bin/pre-commit run --all-files --hook-stage pre-push` pass on the merged tree.

Conventional commits, merge commits (no squash), never `--no-verify`.
