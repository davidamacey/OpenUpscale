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
./openupscale.sh compare "episode.avi"              # blind test of the engines
./openupscale.sh upscale "episode.avi"              # one file, 1080p
./openupscale.sh upscale "My Show/" -o /path/out    # a whole folder; rerun to resume
```

Run `./openupscale.sh help` for all options (`--height`, `--gpu`, `--motion`, `--quality`, `--model`).

## Web app

Browse your media, compare models blind and queue upscales from the browser.

```bash
./setup-openupscale.sh   # first run writes .env: set the MEDIA_ folders, then run it again
./openupscale.sh start   # then open http://127.0.0.1:5480
./openupscale.sh stop
```

There is no sign-in: the page listens on this machine only unless `APP_BIND` in `.env` says otherwise. To have
[OpenSuite](https://github.com/davidamacey/OpenSuite) check it, add `docker-compose.suite.yaml` to `COMPOSE_FILE`.
Set `PLEX_URL` and `PLEX_TOKEN` in `.env` for titles and artwork from Plex; without them the browser uses pictures
beside the videos or a still frame.

## What it does

- Keeps the picture's shape (4:3 becomes 1440x1080, with no black bars baked in).
- Restores how frames were stored: inverse telecine for film, field-rate deinterlacing for interlaced video.
- Copies audio and subtitles unchanged.
- Never modifies source files, and refuses to write inside the source folder.
- Writes each file completely before giving it its name, and skips finished files.

## What to expect

- Preview before a long run. The default model was made for animation: on live action it sharpens edges and
  removes noise, but can make skin, wood and fabric look smooth or painted and can distort small text.
- It is not quick: a 30 s 640x480 sample took about 3 minutes on an RTX A6000 that other jobs were also using.
- Motion detection is automatic but not infallible. Check `info` and a preview; override with `--motion`.

## Documentation

| Doc | What |
| --- | --- |
| [docs/library.md](docs/library.md) | what is in the library and what is worth upscaling |
| [docs/models.md](docs/models.md) | models, containers and scripts on hand |
| [docs/roadmap.md](docs/roadmap.md) | what is next, in order |
| [docs/personal-media.md](docs/personal-media.md) | home videos that could be upscaled |
| [docs/testing.md](docs/testing.md) | tests, GPU check and engine comparison |
| [docs/design/app_plan.md](docs/design/app_plan.md) | planned web app |
| [docs/research/README.md](docs/research/README.md) | research index and what is out of date |
| [docs/research/review-2026-12-24.md](docs/research/review-2026-12-24.md) | review of the restoration report and lab kit |
| [docs/research/openprocessor-tv-restoration.md](docs/research/openprocessor-tv-restoration.md) | restoration research and plan |
| [docs/research/nvidia.md](docs/research/nvidia.md) | NVIDIA options; why DLSS does not apply |
| [docs/research/market-2026-12.md](docs/research/market-2026-12.md) | models and tools, with sources |
| [docs/existing-work.md](docs/existing-work.md) | where the earlier attempts came from |
| [legacy/](legacy/) | the two earlier attempts, kept for reference, unmaintained |

## License

[AGPL v3](LICENSE). The models and video2x keep their own licenses.
