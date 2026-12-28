---
slug: /
---

# OpenUpscale

OpenUpscale makes old television, films and home videos sharper and bigger, on your own NVIDIA graphics card. There are no accounts, and your videos never leave your machine.

It is a command line and, if you want it, a web app. Both run the same program, so a file comes out the same either way.

## What it does

- **Upscales** a file, a folder, a season or a whole show to 480, 720, 1080 or 2160 lines, with a choice of [models](models/choosing.md).
- **Repairs motion** first: film that was spread over 30 frames a second, shifted fields and true interlacing.
- **Keeps the rest**: sound, subtitles, fonts and chapters are copied, and the shape of the picture stays as it was.
- **Encodes once, on the card**, in HEVC, H.264 or AV1. See [Encoding](quality/encoding.md).
- **Helps you choose** with previews and a [blind judge](web-app/judging.md), where you rank versions before you see which model made them.
- **Checks itself**: a faster engine is used only while its pictures match the model in full precision, and every finished file is checked before it gets its name.

## Where to go

| You want to | Read |
| --- | --- |
| know whether your machine can do it | [Requirements](getting-started/requirements.md) |
| install it | [Install](getting-started/install.md) |
| upscale one file now | [First upscale](getting-started/first-upscale.md) |
| pick a model | [Choosing a model](models/choosing.md) |
| make files smaller or better | [The finished file](quality/finished-file.md) |
| fix something | [Troubleshooting](operations/troubleshooting.md) |
| see what this version holds | [Release notes](development/release-notes.md) |
| see what is still unproven | [What is untested](development/untested.md) |

:::caution[Not released yet]

The version is 0.1.0 and the repository is not published. Try a preview on your own material before a long run, and read [What is untested](development/untested.md).

:::
