## Description

<!-- What does this change, and why? -->

Closes #

## Testing

<!-- The commands you ran and what they showed. -->

- [ ] `.venv/bin/pre-commit run --all-files`
- [ ] `.venv/bin/pre-commit run --all-files --hook-stage pre-push`, which runs the tests
- [ ] `scripts/gpu_tests.sh` and `scripts/gpu_smoke.sh`, if the model runner changed

## Checklist

- [ ] New behaviour has a test that failed without it
- [ ] Docs, `.env.example` and `CHANGELOG.md` say what changed
- [ ] Nothing private is in the diff: addresses, host names, names, e-mails, credentials, your own media
- [ ] No timings of NVIDIA VSR, which its licence keeps private
- [ ] I offer this contribution under the AGPL-3.0, as [CONTRIBUTING.md](../CONTRIBUTING.md) says
