# OpenUpscale

Make old TV shows, home videos and photos sharper and bigger, on your own NVIDIA GPU. One script or a web app, no accounts,
nothing leaves your machine. Built on Real-ESRGAN, SPAN, NVIDIA's video libraries and ffmpeg.

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL%20v3-blue.svg)](LICENSE)

## Requirements

Linux, an NVIDIA GPU with its driver, Docker with Compose and the
[NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html),
`ffmpeg` and `curl`, and about 25 GB of free disk.

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/davidamacey/OpenUpscale/main/setup-openupscale.sh | bash
```

It downloads the few files that run OpenUpscale into `./openupscale`, checks your machine and says how to fix what is missing, asks a few questions, pulls the images (about 7 GB) and the
models, and starts the app. Nothing is built. Run it again to update.

One question is whether you **accept NVIDIA's terms** for TensorRT and NVIDIA's own upscaler. Both are in the image and
[stay off until you do](docs/licences.md#nvidias-parts-need-your-yes); without them everything works but the `vsr` models, more slowly.
To answer nothing, add `bash -s -- --yes` (and `--accept-nvidia-license`) in place of `bash`; [all options](docs/usage.md#install).

To work on the code, clone the repository instead and see [CONTRIBUTING](CONTRIBUTING.md):

```bash
git clone https://github.com/davidamacey/OpenUpscale.git && cd OpenUpscale
./setup-openupscale.sh --build    # builds the images from these files; without the option it pulls them
```

## First upscale

Open <http://127.0.0.1:5480>, go to **Videos**, pick a video and press **Queue**. The finished file appears in `openupscale/output/`.

From the command line, in the `openupscale` folder:

```bash
./openupscale.sh preview "episode.avi"    # 30 s sample and a side-by-side picture, in output/previews/
./openupscale.sh upscale "episode.avi"    # the whole file at 1080p, in output/
./openupscale.sh upscale "My Show/"       # a folder; run again to resume
```

`compare` makes a blind test of the models; `help <command>` lists the options.

## Photos

```bash
./openupscale.sh photo ~/Pictures/2004                 # a folder, twice as wide and high, in output/
./openupscale.sh photo old.jpg --scale 4 --clean jpeg  # one photo, four times, compression marks removed first
```

It takes JPEG, PNG, TIFF, WebP, AVIF and HEIC and keeps colours and metadata; in the web app, go to **Photos** and upload
them or pick a folder. A model can get small lettering and faces wrong: keep your originals and look at a preview first.
[Photos](docs/photos.md)

## Web app

Browse or upload your videos and photos, compare models blind and queue upscales: `./openupscale.sh start`, then <http://127.0.0.1:5480>.

> **There is no sign-in until you turn it on.** The page therefore listens on your own machine only. Before you open it to
> your home network (`APP_BIND=0.0.0.0` in `.env`), run `scripts/set_passphrase.sh`; otherwise everybody on the network can
> use it, see your videos and photos, upload and download. Do not put it on the internet. [Who can open it](docs/usage.md#who-can-open-it)

[Plex](docs/usage.md#plex), [sign-in](docs/usage.md#who-can-open-it) and a home sign-in gate are optional.

Something not working? `./openupscale.sh doctor` says what is wrong and how to fix it.
Behaviour, limits and settings: [docs/usage.md](docs/usage.md).

## Documentation

The same, easier to read: [davidamacey.github.io/OpenUpscale](https://davidamacey.github.io/OpenUpscale/).

| Doc | What |
| --- | --- |
| [docs/releases/v0.3.0.md](docs/releases/v0.3.0.md) | what is new in 0.3.0 |
| [docs/photos.md](docs/photos.md) | photos: how to use them, which model, what is kept and dropped, limits |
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

[AGPL v3](LICENSE). The models and the software it uses keep their own licenses: [docs/licences.md](docs/licences.md).
