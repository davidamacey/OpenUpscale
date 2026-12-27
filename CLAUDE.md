# OpenUpscale

Upscale old SD video. Entry point: `openupscale.sh` (bash, with `scripts/motion.sh` and `scripts/compare.sh`); tests in
`tests/` (pytest, no GPU needed). How to test and compare: `docs/testing.md`.

**Start here:** `docs/roadmap.md` (the one plan; research index in `docs/research/README.md`). The audit (`docs/audit-2026-12-24.md`) has open defects; do not run a model
comparison or batch before stage 1 is done. Home videos: `docs/personal-media.md`.

- Model runner: `runner/upscale_frames.py` (one file per concern beside it). Weights: `models/manifest.tsv`,
  `scripts/fetch_models.sh`; model store path in `.env`.
- AI grade: `grader/` measures (child process of the worker), `backend/app/services/grading.py` and
  `backend/app/grading/*.json` turn that into a grade. No API answer may show any of it before a round is scored.
- Web app: `backend/` (FastAPI, Celery), `frontend/` (SvelteKit), `docker-compose.yml`; contract in
  `backend/app/schemas.py`. The worker runs `openupscale.sh` itself.
- Deployed like OpenSuite: `docs/design/suite_alignment_plan.md`. Secrets are files in `secrets/` (`scripts/make_secrets.sh`), never read them.
- Docs site: `docs-site/` (Docusaurus). Its pages include `docs/*.md` and data files; change the source, not a copy
  (`docs-site/plugins/repo-content.ts`). No library titles, LAN addresses or personal names in anything it shows.
- `legacy/` is the earlier attempts, unmaintained and outside the gates. Do not extend it; lift code out instead.
- Media inventory: `scripts/inventory.py`; findings in `docs/library.md`.
- `third_party/` is imported as delivered (the restoration lab kit, Google's UVQ). Lift code out instead of editing it.
- `results/`, `output/`, `weights/` are local and ignored.
- Source media is read-only. The owner's TV library is `/media/tv`: never write there.
- GPUs are shared: check `nvidia-smi` before a run, and book long runs over relay.
- Gates: `.venv/bin/pre-commit run --all-files` (and `--hook-stage pre-push`), `.venv/bin/pytest`.
- Web app work follows `docs/design/app_plan.md` and the API, database, Python, Svelte and Docker rules.
