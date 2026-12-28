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

A merge into `main` counts as done only after `.venv/bin/pre-commit run --all-files`, and the same with
`--hook-stage pre-push` (it runs every test), pass on the merged tree. CI runs both again on a push.

This is a public repository: leave LAN addresses, host names, personal names, credentials, your own media
and timings of NVIDIA VSR (its licence keeps them private) out of code, docs, issues and logs. A contribution is
offered under the [AGPL v3](LICENSE).

## Release

1. Set `VERSION` and the version in both `package.json` (`npm version X.Y.Z --no-git-tag-version`), write the contract (`cd backend && ../.venv/bin/python -m app.openapi`), move the changelog's Unreleased entries under it, write `docs/releases/vX.Y.Z.md` (shown on the docs site), and commit.
2. `scripts/build_images.sh runner api worker frontend`, then `scripts/scan_images.sh`: every image, the local ones too.
3. `scripts/release/build_push.sh` builds, checks, scans and tags the three images that are published ([what they may hold](docs/licences.md)); add `--push` to upload.
4. `git tag -a vX.Y.Z`, push the tag, then `gh release create`, with a link to the notes.

## Commits

Conventional commits, merge commits (no squash), never `--no-verify`.
