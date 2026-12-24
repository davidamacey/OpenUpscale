# OpenUpscale

Upscale old SD video. Entry point: `openupscale.sh` (bash, with `scripts/motion.sh` and `scripts/compare.sh`); tests in
`tests/` (pytest, no GPU needed). How to test and compare: `docs/testing.md`.

- `legacy/` is the earlier attempts, unmaintained and outside the gates. Do not extend it; lift code out instead.
- Media inventory: `scripts/inventory.py`; findings in `docs/library.md`.
- `third_party/` is imported as delivered (the restoration lab kit). Lift code out instead of editing it.
- `results/`, `output/`, `weights/` are local and ignored.
- Source media is read-only. The owner's TV library is `/media/tv`: never write there.
- GPUs are shared: check `nvidia-smi` before a run, and book long runs over relay.
- Gates: `.venv/bin/pre-commit run --all-files` (and `--hook-stage pre-push`), `.venv/bin/pytest`.
- Web app work follows `docs/design/app_plan.md` and the API, database, Python, Svelte and Docker rules.
