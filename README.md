# OpenUpscale

Make old TV shows and home videos sharper and bigger, on your own NVIDIA GPU. One script, no accounts,
nothing leaves your machine. Built on Real-ESRGAN, SPAN, NVIDIA's video libraries and ffmpeg.

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL%20v3-blue.svg)](LICENSE)

## Requirements

Linux, an NVIDIA GPU with its driver, Docker with the
[NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html),
`ffmpeg`, and about 25 GB of free disk (13 GB download).

## Install

```bash
git clone https://github.com/davidamacey/OpenUpscale.git && cd OpenUpscale
./setup-openupscale.sh          # add --web for the web app, --yes to ask nothing
```

The repository is not published yet: until it is, use your own copy. Setup says what it will download before it does, and is safe to run again.

## First upscale

```bash
./openupscale.sh preview "episode.avi"    # 30 s sample and a side-by-side picture, in output/previews/
./openupscale.sh upscale "episode.avi"    # the whole file at 1080p, in output/
./openupscale.sh upscale "My Show/"       # a folder; run again to resume
```

`compare` makes a blind test of the models; `help <command>` lists the options.

## Web app

Browse your media, compare models blind and queue upscales.

```bash
./setup-openupscale.sh --web    # finds or asks for your media folders
./openupscale.sh start          # then open http://127.0.0.1:5480
```

[Plex](docs/usage.md#plex), [sign-in](docs/usage.md#who-can-open-it) and a home sign-in gate are optional.

Something not working? `./openupscale.sh doctor` says what is wrong and how to fix it.
Behaviour, limits and settings: [docs/usage.md](docs/usage.md).

## Documentation

| Doc | What |
| --- | --- |
| [docs/releases/v0.1.0.md](docs/releases/v0.1.0.md) | what version 0.1.0 does, what was tested and what was not |
| [docs/usage.md](docs/usage.md) | install options, what it does, what to expect, web app |
| [docs/encoding.md](docs/encoding.md) | how the finished file is encoded, what each codec costs |
| [docs/handover.md](docs/handover.md) | start here to work on the code: map, checks, how to add things, what is open |
| [docs/sources.md](docs/sources.md) | which videos are worth upscaling, and how long it takes |
| [docs/comparison.md](docs/comparison.md) | speed and picture beside video2x and trtvideo |
| [docs/models.md](docs/models.md) | models on hand, how fast each is, what was checked |
| [docs/quality.md](docs/quality.md) | picture quality of each model, measured, and what the measures cannot say |
| [docs/roadmap.md](docs/roadmap.md) | what is next, in order |
| [docs/testing.md](docs/testing.md) | tests, GPU check and engine comparison |
| [docs/design/suite_alignment_plan.md](docs/design/suite_alignment_plan.md) | how it is deployed like the other Open apps |
| [docs/design/app_plan.md](docs/design/app_plan.md) | design of the web app |
| [docs/research/README.md](docs/research/README.md) | research index and what is out of date |
| [docs/research/review-2026-12-24.md](docs/research/review-2026-12-24.md) | review of the restoration report |
| [docs/research/openprocessor-tv-restoration.md](docs/research/openprocessor-tv-restoration.md) | restoration research and plan |
| [docs/research/nvidia.md](docs/research/nvidia.md) | NVIDIA options; why DLSS does not apply |
| [docs/research/market-2026-12.md](docs/research/market-2026-12.md) | models and tools, with sources |
| [legacy/](legacy/) | the two earlier attempts, kept for reference, unmaintained |

## License

[AGPL v3](LICENSE). The models keep their own licenses.
