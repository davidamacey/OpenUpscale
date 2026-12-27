# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/).

## [Unreleased]

### Added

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
- Model runner for SPAN, Real-ESRGAN and NVIDIA VSR, a checksummed model manifest and an image build script.
- Fixed: rotated video, MP4 subtitles, DVD LPCM audio, SD to HD colour, and short output being published.
- Fixed: a failed or interrupted run no longer publishes a cut-off file; `gpu_smoke.sh` can now pass.
- Read-only library inventory, media profile and model list.
- Blind engine comparison, plain-resize control engine and a GPU smoke test.
- Earlier attempts imported with their history under `legacy/`.
- Plans and research under `docs/`.
- TV restoration report, its review, and the lab kit under `third_party/`.
