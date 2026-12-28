# Licences, and what is published

OpenUpscale is under the [AGPL v3](../LICENSE). It uses software and models of others, which keep their own licences; the short list is in [NOTICE](../NOTICE). This page says why
some images are on Docker Hub and others are built on your machine. It is what we read and concluded on 27 December 2026, not legal advice.

| Image | On Docker Hub | Why |
| --- | --- | --- |
| `openupscale-api` | yes | Python, FFmpeg from Alpine Linux and the app: free software only |
| `openupscale-frontend` | yes | nginx and the page |
| `openupscale-worker`, `openupscale-runner` | no | they hold NVIDIA's libraries beside GPL software, see below |
| `openupscale-seedvr` | no | the same, with a part of ComfyUI (GPL v3) |

For the last three, `./setup-openupscale.sh` downloads each part from its own publisher (PyTorch, NVIDIA, the Python Package Index, Ubuntu, GitHub) and puts them together on
your machine. Nothing is compiled. By downloading NVIDIA's parts you accept NVIDIA's terms for them; setup names them before it asks to continue. What you build is for your own
use: do not upload it.

## Why the worker is not published

What the licences inside the packages say:

- **CUDA libraries that PyTorch needs.** The CUDA Toolkit EULA lets an application with its own material functionality ship the files of its Attachment A (section 1.1.2 and
  2.6), and cuDNN's supplement allows its runtime files (section 2). By themselves these could be in a published image, as in PyTorch's own.
- **TensorRT.** Section 12.1 of its licence allows an application to ship two libraries, `libnvinfer` and `libnvinfer_plugin`. The package also holds the builder's libraries and
  the ONNX parser, which we need to build an engine for your card, and which are not named.
- **`nvidia-vfx`** (`vsr`, `vsr-ultra`). NVIDIA's software licence and product terms forbid distribution except as part of a product under their conditions, "in any
  publicly accessible software repositories" included (section 8.5), and any use that puts the software under an open-source licence (section 8.8). The CUDA EULA has the like (section 1.2, point 5).
- **PyAV**, which reads and writes video in the same process as the models, brings an FFmpeg with x264 and x265, which are GPL. The GNU project holds that parts made to run
  together in one address space are [almost surely one program](https://www.gnu.org/licenses/gpl-faq.html#MereAggregation), and that a container
  [changes nothing about that](https://www.gnu.org/licenses/gpl-faq.html#AggregateContainers). FFmpeg's own build counts the
  [CUDA SDK as nonfree](https://github.com/FFmpeg/FFmpeg/blob/master/configure), which with the GPL gives a program that
  [cannot be passed on](https://github.com/FFmpeg/FFmpeg/blob/master/LICENSE.md). Private use is free of all this.

So an image without TensorRT and `nvidia-vfx` would still leave the last point open, and would be slower. Other projects publish such images; we found no text that clearly
allows it, so we do not. What would settle it: an FFmpeg without GPL parts for PyAV, and a written permission in OpenUpscale's own licence to combine it with NVIDIA's libraries.

## Where to read them

After the installation the texts are in the images, for example:

```bash
docker run --rm --entrypoint sh openupscale-runner:local -c \
    'cat /opt/venv/lib/python3.12/site-packages/tensorrt_cu12_libs-*.dist-info/licenses/LICENSE.txt'
```

NVIDIA's texts online: [CUDA](https://docs.nvidia.com/cuda/eula/index.html),
[software licence](https://www.nvidia.com/en-us/agreements/enterprise-software/nvidia-software-license-agreement/). The source of the FFmpeg in the published api image is that of
[Alpine Linux](https://gitlab.alpinelinux.org/alpine/aports/-/tree/master/community/ffmpeg).

## Models

Weights are downloaded on request from their authors and are in no image and not in this repository. Source, licence and checksum of each file are in
[models/manifest.tsv](../models/manifest.tsv) and on the app's **Models** and **Settings** pages. Some need the author to be named when you pass on what you made.
