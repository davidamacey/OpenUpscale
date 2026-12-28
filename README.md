# OpenUpscale

Make old TV shows and home videos sharper and bigger, on your own NVIDIA GPU. One script, no accounts,
nothing leaves your machine. Built on Real-ESRGAN, SPAN, NVIDIA's video libraries and ffmpeg.

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL%20v3-blue.svg)](LICENSE)

## Requirements

Linux, an NVIDIA GPU with its driver, Docker with the
[NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html),
`ffmpeg`, and about 15 GB of free disk (25 GB if you build the images yourself).

## Install

```bash
git clone https://github.com/davidamacey/OpenUpscale.git && cd OpenUpscale
./setup-openupscale.sh --published    # the images from Docker Hub: nothing is built
./openupscale.sh start                # then open http://127.0.0.1:5480
```

Setup checks the machine, finds or asks for your media folders, says what it will download before it does, and is safe to
run again.

It also asks whether you **accept NVIDIA's terms** for TensorRT and NVIDIA's own upscaler. They are not in the images, since
[others may not simply pass them on](docs/licences.md): with your yes, your machine gets them from NVIDIA. Without them
everything works but the `vsr` models, more slowly. In a script, add `--accept-nvidia-license`.

SeedVR2 is only in images that you [build yourself](docs/licences.md#what-the-published-worker-leaves-out):
`./setup-openupscale.sh --web`, or without `--web` for the command line alone.

## First upscale

```bash
./openupscale.sh preview "episode.avi"    # 30 s sample and a side-by-side picture, in output/previews/
./openupscale.sh upscale "episode.avi"    # the whole file at 1080p, in output/
./openupscale.sh upscale "My Show/"       # a folder; run again to resume
```

`compare` makes a blind test of the models; `help <command>` lists the options.

## Web app

Browse your media, compare models blind and queue upscales: `./openupscale.sh start`, then <http://127.0.0.1:5480>.

> **There is no sign-in until you turn it on.** The page therefore listens on your own machine only. Before you open it to
> your home network (`APP_BIND=0.0.0.0` in `.env`), run `scripts/set_passphrase.sh`; otherwise everybody on the network can
> use it and see your videos. Do not put it on the internet. [Who can open it](docs/usage.md#who-can-open-it)

[Plex](docs/usage.md#plex), [sign-in](docs/usage.md#who-can-open-it) and a home sign-in gate are optional.

Something not working? `./openupscale.sh doctor` says what is wrong and how to fix it.
Behaviour, limits and settings: [docs/usage.md](docs/usage.md).

## Documentation

The same, easier to read: [davidamacey.github.io/OpenUpscale](https://davidamacey.github.io/OpenUpscale/).

| Doc | What |
| --- | --- |
| [docs/releases/v0.2.0.md](docs/releases/v0.2.0.md) | what is new in 0.2.0 |
| [docs/licences.md](docs/licences.md) | what the images hold and leave out, and NVIDIA's terms |
| [docs/releases/v0.1.0.md](docs/releases/v0.1.0.md) | what it does, what was tested and what was not |
| [docs/usage.md](docs/usage.md) | install options, what it does, what to expect, web app |
| [docs/encoding.md](docs/encoding.md) | how the finished file is encoded, what each codec costs |
| [docs/handover.md](docs/handover.md) | start here to work on the code: map, checks, how to add things, what is open |
| [docs/sources.md](docs/sources.md) | which videos are worth upscaling, and how long it takes |
| [docs/comparison.md](docs/comparison.md) | speed and picture beside video2x and trtvideo |
| [docs/models.md](docs/models.md) | models on hand, how fast each is, what was checked |
| [docs/quality.md](docs/quality.md) | picture quality of each model, measured, and what the measures cannot say |
| [docs/reproduce.md](docs/reproduce.md) | measure it yourself: every test, on your own videos |
| [docs/roadmap.md](docs/roadmap.md) | what is next, in order |
| [docs/testing.md](docs/testing.md) | tests, GPU check and engine comparison |
| [docs/design/app_plan.md](docs/design/app_plan.md) | design of the web app |
| [docs/research/README.md](docs/research/README.md) | research index and what is out of date |
| [docs/research/openprocessor-tv-restoration.md](docs/research/openprocessor-tv-restoration.md) | restoration research and plan |
| [docs/research/nvidia.md](docs/research/nvidia.md) | NVIDIA options; why DLSS does not apply |
| [docs/research/market-2026-12.md](docs/research/market-2026-12.md) | models and tools, with sources |
| [legacy/](legacy/) | the two earlier attempts, kept for reference, unmaintained |

## License

[AGPL v3](LICENSE), with an [additional permission](LICENSE-EXCEPTION.md) for NVIDIA's libraries. The models and the software it uses keep their own licenses: [docs/licences.md](docs/licences.md).
