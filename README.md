# OpenUpscale

Make old TV shows and home videos sharper and bigger, on your own NVIDIA GPU. One script, no accounts,
nothing leaves your machine. Built on [video2x](https://github.com/k4yt3x/video2x) (Real-ESRGAN) and ffmpeg.

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL%20v3-blue.svg)](LICENSE)

## Quick start

You need Linux, Docker with the
[NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html),
and `ffmpeg`.

```bash
./openupscale.sh setup                              # checks the machine, pulls the engine
./openupscale.sh preview "episode.avi"              # 30 s sample and a side-by-side picture
./openupscale.sh upscale "episode.avi"              # one file, 1080p
./openupscale.sh upscale "My Show/" -o /path/out    # a whole folder; rerun to resume
```

Run `./openupscale.sh help` for all options (`--height`, `--gpu`, `--deinterlace`, `--quality`, `--model`).

## What it does

- Keeps the picture's shape (4:3 becomes 1440x1080, with no black bars baked in).
- Detects interlaced video and deinterlaces it first.
- Copies audio and subtitles unchanged.
- Never modifies source files, and refuses to write inside the source folder.
- Writes each file completely before giving it its name, and skips finished files.

## What to expect

- Preview before a long run. The default model was made for animation: on live action it sharpens edges and
  removes noise, but can make skin, wood and fabric look smooth or painted and can distort small text.
- It is not quick: a 30 s 640x480 sample took about 3 minutes on an RTX A6000 that other jobs were also using.
- **Known limit with interlaced sources:** film transferred to video (telecine) is deinterlaced instead of
  inverse telecined, and true interlaced video comes out at half its motion rate. Fix planned: [plan](docs/plan.md).

## Documentation

| Doc | What |
| --- | --- |
| [docs/plan.md](docs/plan.md) | model bake-off and library plan |
| [docs/design/app_plan.md](docs/design/app_plan.md) | planned web app |
| [docs/research/review-2026-12-24.md](docs/research/review-2026-12-24.md) | review of the restoration report and lab kit |
| [docs/research/openprocessor-tv-restoration.md](docs/research/openprocessor-tv-restoration.md) | restoration research and plan |
| [docs/research/market-2026-12.md](docs/research/market-2026-12.md) | models and tools, with sources |
| [docs/existing-work.md](docs/existing-work.md) | where the earlier attempts came from |
| [legacy/](legacy/) | the two earlier attempts, kept for reference, unmaintained |

## License

[AGPL v3](LICENSE). The models and video2x keep their own licenses.
