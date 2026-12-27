# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/).

## [Unreleased]

### Added

- `scripts/bench.py`: every engine end to end on one video, with speed, stages, card use and a picture check.
- TensorRT engines for the Real-ESRGAN and SPAN models, built on first use and used only while their pictures match
  the model in full precision; PyTorch takes over otherwise, and the report says why.
- The picture stays on the graphics card from colour conversion to NVENC and is encoded once. Colours are 1.2 of 255
  brighter than before, which is the correct value: do not compare with older blind rounds.
- Removed: the video2x engine and `--no-runner`. `realesr-animevideov3` and `realesrgan-plus` now mean `anime` and
  `x4plus`; the default model is `anime`.
- Fixed: sound out of step when a file's picture starts later than its sound.
- Hooks for JSON, Dockerfiles and the web app's types, and migration tests on a throwaway PostgreSQL 18.
- One command installs the command line or the web app, finding media folders and stating download sizes;
  `openupscale.sh doctor` checks the machine; help per command and plainer errors.
- `openupscale.sh`: setup, info, preview, compare and upscale of a file or folder.
- Motion detection with inverse telecine, field match and field-rate deinterlacing.
- Web app: media browser, blind model judging, upscale queue; status address and network for OpenSuite.
- Gallery view of videos with a grid or list switch: pictures and titles from Plex (optional), a file beside the
  video, or a still frame.
- AI grade of every version in a blind round, measured against a plain resize. It is hidden until the scores are
  saved, never decides a winner and is marked experimental until it is shown to agree with the owner. `AI_GRADE`
  turns it off; `AI_GRADE_FACES` adds a face check (off by default).
- Optional household sign-in for the web app (`scripts/set_passphrase.sh`), and `docker-compose.gate.yaml` for a home
  sign-in gate. `scripts/scan_images.sh` checks the images for vulnerabilities.
- Web app: PostgreSQL 18 (`scripts/migrate_pg17_to_18.sh` copies an existing database), secrets in files instead of
  `.env`, a separate migration step, read-only containers with limits, and settings checked at start.
- Model runner for SPAN, Real-ESRGAN (now also `x4plus`) and NVIDIA VSR, a checksummed model manifest and an image build script.
- Fixed: rotated video, MP4 subtitles, DVD LPCM audio, SD to HD colour, and short output being published.
- Fixed: a failed or interrupted run no longer publishes a cut-off file; `gpu_smoke.sh` can now pass.
- Read-only library inventory, media profile and model list.
- Blind engine comparison, plain-resize control engine and a GPU smoke test.
- Earlier attempts imported with their history under `legacy/`.
- Plans and research under `docs/`.
- TV restoration report, its review, and the lab kit under `third_party/`.
