# Handover

For whoever works on the code next, person or agent. State of 29 December 2026, version 0.3.0 ([release notes](releases/v0.3.0.md)). Details are in the linked documents; when this page and the code
disagree, the code is right.

## Where things are

| Path | What |
| --- | --- |
| `openupscale.sh` | the command line; it sources one file per concern from `scripts/` (`motion.sh`, `output.sh`, `place.sh`, `compare.sh`, `doctor.sh`, ...) |
| `setup-openupscale.sh` | installs: images, weights, `.env`, secrets |
| `runner/` | makes the pictures, in Docker: decode, repair motion, model, resize, encode. `upscale_frames.py` starts it for videos, `upscale_photos.py` for photos |
| `photos/` | reading, checking and writing photos: formats, colour, metadata. No PyTorch; the app and the runner both use it |
| `models/engines.tsv`, `models/manifest.tsv` | the models that are offered; the weight files with address, licence and checksum |
| `backend/app/` | `api/` (thin handlers), `services/`, `repositories/` (all SQL), `worker/` (Celery tasks), `schemas.py` (the contract) |
| `backend/migrations/` | Alembic revisions |
| `frontend/src/` | SvelteKit pages; tests with a stand-in API in `src/tests/` |
| `grader/`, `backend/app/grading/` | measurements and limits of the AI grade |
| `tests/` | pytest; `tests/db` needs Docker, `tests/gpu` a graphics card |
| `scripts/guards/` | the repository's own checks, with baselines that may only shrink |
| `docs-site/` | the documentation site, made from these documents |
| `third_party/uvq/` | Google's UVQ, not edited here |
| `legacy/` | two earlier attempts, not maintained and outside the checks |

The worker runs `openupscale.sh` itself, so the web app and the command line make the same video. For photos the worker keeps the runner of `runner/upscale_photos.py`
loaded and gives it one photo after another (`backend/app/worker/photos.py`); the command line starts the same program through `scripts/photos.sh`. How a video goes
through: [GPU pipeline](design/gpu_pipeline_plan.md), [web app design](design/app_plan.md). Photos and uploads: [plan](design/image_upscaling_plan.md).

## Run and test

- Install and use: [README](../README.md). Development set-up, checks and release: [CONTRIBUTING](../CONTRIBUTING.md).
- `.venv/bin/pytest` needs ffmpeg and no graphics card. `npm --prefix frontend test` runs the page tests.
- On a card: `scripts/gpu_tests.sh 0`, `scripts/gpu_smoke.sh 0`, `scripts/bench.py` ([testing](testing.md#on-the-gpu)).
- After a change, `scripts/build_images.sh` makes the web app's images (add `runner` after a change in `runner/`), and `./openupscale.sh start`
  replaces the running containers. `./openupscale.sh doctor` checks the installation.
- Checks run at commit, at merge and at push; CI runs the commit and push stages again. Never skip one. [Release steps](../CONTRIBUTING.md#release).

## Rules that are easy to break

- Media folders are read-only. Results go to the output folder under another name first, are checked, and never replace a file.
- No answer of the API may show an engine, a grade, a time or a size of a blind round before it is scored: `tests/backend/test_api_blind.py`.
- TensorRT and NVIDIA's `nvvfx` never run in one process, and the runner stays on CUDA 12 because of `nvvfx`.
- NVIDIA's licence keeps benchmark results of its VSR private: no timing or score of `vsr` and `vsr-ultra` in code, documents, commits or issues.
- A model runs in lower precision only if its pictures pass the check against full precision (`FULL_STAGES` in `runner/weights.py`; for photos `HALF` in `runner/photo_models.py`).
- A photo is read back and checked before it counts as done (`photos/check.py`). Keep colours and metadata as [the photos page](photos.md#what-is-kept-converted-and-dropped) says.
- An uploaded file is untrusted: what it is, is decided from its content, and only what is in the list of formats is opened. A photo that is in an unscored blind round cannot be downloaded.
- Nothing private: no titles of somebody's collection, folder names, addresses or secrets. `scripts/inventory.py` writes titles; keep its output in `results/`.

## Adding things

**A model:** [the steps](testing.md#adding-an-engine). `tests/test_engine_catalogue.py` fails when the lists differ. A model for one machine needs no code:
`./openupscale.sh add-model`.

A photo model has a few more columns and lists: the last paragraph of the same steps.

**libheif.** Update libheif and libde265 on each of their security releases: the addresses and checksums in `runner/Dockerfile` and `runner/public.Dockerfile`
(the api image takes libheif from Alpine Linux: the pin in `backend/Dockerfile`), then `scripts/build_images.sh` and `scripts/scan_images.sh`.

**A codec:** `NVENC`, `ON_CPU`, `CODECS` and `QUALITY` in `runner/encode.py`; the check and the fallback in `scripts/output.sh`; the help
in `scripts/help.sh`; `Codec` in `backend/app/schemas.py`; its label and rules in `backend/app/services/options.py`. Measure the quality numbers as in
[encoding.md](encoding.md), then update the contract as below.

**A setting or page:** `schemas.py`, then service, repository and, for a new column, an Alembic revision with an index and a query-plan test
(`tests/db/test_query_plans.py`). Write the contract with `cd backend && ../.venv/bin/python -m app.openapi`, the frontend's types with
`npm --prefix frontend run types`, and commit both together. If it changes the picture, it must also be an option of `openupscale.sh`.

**A document:** write it in `docs/` and include it from a page in `docs-site/docs/`; do not copy text.

## What is verified, and what is not

| Verified | How |
| --- | --- |
| motion repair, sizes, colour, sound, file checks | tests on generated clips |
| every built-in model runs and its pictures pass the check | on one RTX A6000 ([pipeline](design/gpu_pipeline_plan.md#16-what-building-packages-0-to-2-showed)) |
| every model, codec, quality word, clean-up filter and kind of source, each finished file in full | `scripts/media_matrix.py` on real clips ([what was checked](models.md#what-was-checked)) |
| photo formats, colour, metadata, the command line and tiling | tests on generated files (`tests/photos/`, `tests/test_photo_cli.py`, `tests/test_tiles.py`) |
| speed and picture beside video2x and trtvideo | one clip, one card, three runs ([comparison](comparison.md)) |
| how near each model comes to a known good picture | four clips, by instruments ([quality](quality.md)) |
| size and loss of codecs | short clips ([encoding](encoding.md)) |
| whole episodes through the queue, two cards at once, every model on an RTX 3080 Ti, a fresh installation, backup and restore | by hand on 27 December 2026 ([what was checked](models.md#what-was-checked)) |

Cannot be tested on the machine this was made on: **AV1 on the card**, which needs an RTX 40 or newer. `av1` writes HEVC there and says so; `av1-cpu` works everywhere.
On a machine with such a card run `scripts/gpu_smoke.sh`, then `scripts/codec_quality.py` for the quality numbers.

Not verified: uploads from real phones, the speed of photos on a quiet machine, which photo model is best (no blind test yet), which model looks best on which kind of source, agreement of the AI grade with a person, a whole season from start to
end, three cards, other distributions and other cards. The list with reasons is on the site under
[Roadmap and what is untested](../docs-site/docs/development/untested.md).

## Open

1. The pilot: blind rounds on held-out clips for each kind of source ([roadmap](roadmap.md), stage 3), then one season.
2. One motion mode for each part of a file that mixes film and video ([known limits](releases/v0.1.0.md#known-limits)).
3. Models that look at several pictures, a warm runner and the other packages of the [GPU pipeline](design/gpu_pipeline_plan.md).
4. TensorRT alone is at the limit of the picture check with `anime`. Where a test card or the like makes it fail, the shared engine takes over on that card
   for good ([pipeline](design/gpu_pipeline_plan.md#18-start-up-x2plus-and-x4plus)).
5. Choose the default photo model by a blind test, and take out the trial models that lose ([plan](design/image_upscaling_plan.md#11-phases-and-lanes)).
6. Photos from camera RAW, HDR photos and an AI grade for photos were left out of 0.3.0 on purpose.
7. While `ALLOWED_HOSTS` is empty and sign-in is off, DNS rebinding is possible ([who can open it](usage.md#who-can-open-it)).

## Open options

- [A Rust engine without Python](design/rust_engine_option.md): not planned (decided on 27 December 2026), written down so that it can be taken up later.
