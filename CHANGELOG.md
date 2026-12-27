# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/).

## [Unreleased]

### Added

- One command installs the command line or the web app, finding media folders and stating download sizes;
  `openupscale.sh doctor` checks the machine; help per command and plainer errors.
- `openupscale.sh`: setup, info, preview, compare and upscale of a file or folder.
- Motion detection with inverse telecine, field match and field-rate deinterlacing.
- Web app: media browser, blind model judging, upscale queue; status address and network for OpenSuite.
- Gallery view of videos with a grid or list switch: pictures and titles from Plex (optional), a file beside the
  video, or a still frame.
- Model runner for SPAN, Real-ESRGAN and NVIDIA VSR, a checksummed model manifest and an image build script.
- Fixed: rotated video, MP4 subtitles, DVD LPCM audio, SD to HD colour, and short output being published.
- Fixed: a failed or interrupted run no longer publishes a cut-off file; `gpu_smoke.sh` can now pass.
- Read-only library inventory, media profile and model list.
- Blind engine comparison, plain-resize control engine and a GPU smoke test.
- Earlier attempts imported with their history under `legacy/`.
- Plans and research under `docs/`.
- TV restoration report, its review, and the lab kit under `third_party/`.
