# Licences, and what is published

OpenUpscale is under the [AGPL v3](../LICENSE). It uses software and models of others, which keep their own licences; the short list is in [NOTICE](../NOTICE). This page says what
is on Docker Hub, what is not, and why. It is what we read and concluded on 28 December 2026, not legal advice.

| Image | On Docker Hub | What it holds |
| --- | --- | --- |
| `openupscale-api` | yes | Python, FFmpeg from Alpine Linux and the app: free software only |
| `openupscale-frontend` | yes | nginx and the page |
| `openupscale-worker` | yes, since 0.2.0 | the app, PyTorch, those of NVIDIA's libraries that may be passed on, and FFmpeg |
| `openupscale-runner`, `openupscale-seedvr` and the worker that is built from them | no: built on your machine | every model, with TensorRT, `nvidia-vfx` and a part of ComfyUI |

## What the published worker leaves out

| Left out | Without it | How to have it |
| --- | --- | --- |
| TensorRT, NPP, `nvidia-vfx` | `vsr` and `vsr-ultra` do not run; the other models run in PyTorch, which is slower for most | accept NVIDIA's terms, below |
| SeedVR2's program, from ComfyUI (GPL v3) | SeedVR2 does not run | build the images yourself, below |
| x264 and x265 inside Python | nothing: the separate `ffmpeg` program encodes with them when the card does not | |

**To accept NVIDIA's terms**, read them ([links](#where-to-read-them)), then run

```bash
./setup-openupscale.sh --accept-nvidia-license
```

or write `NVIDIA_LICENSE_ACCEPTED=yes` in `.env` and start the app again. Your machine then downloads those parts from NVIDIA's own package index, once, into the folder of the engines
(`ENGINE_CACHE_DIR`). Each file is held to a checksum. Nothing but a plain `yes` counts, and `--yes` of setup does not. To take it back, write `no`, start again, and delete the folder `nvidia-parts` there.

**To build the images yourself**, with every model: take `:docker-compose.prod.yml` out of `COMPOSE_FILE` in `.env` and run `./setup-openupscale.sh`. It downloads each part from its
publisher and puts them together on your machine. By going on you accept NVIDIA's terms for them. What you build is for your own use: do not upload it.

## Why it may be published

What the licences say. The first two rows are read from the texts inside the packages, or from NVIDIA's page where the package has none or an older one.

- **CUDA libraries that PyTorch needs.** The CUDA Toolkit EULA lets an application with its own material functionality ship the files of its Attachment A (sections 1.1.2 and 2.6 of
  [the text for 12.6](https://docs.nvidia.com/cuda/archive/12.6.3/eula/index.html)). The supplements of cuDNN, [cuSPARSELt](https://docs.nvidia.com/cuda/cusparselt/license.html) and
  [NVSHMEM 3.4.5](https://github.com/NVIDIA/nvshmem/blob/v3.4.5-0/License.txt) allow their runtime files (section 2 of each). NCCL is under the BSD licence, CV-CUDA under Apache 2.0.
  These libraries are part of the program and stay under NVIDIA's terms: you may not take them out and pass them on by themselves, take them apart or change them.
- **TensorRT.** Section 12.1 of its licence names two libraries, `libnvinfer` and `libnvinfer_plugin`. Building an engine for your card needs more than those, so the image has none of it.
- **`nvidia-vfx`.** NVIDIA's software licence forbids distribution unless its terms grant it, "in any publicly accessible software repositories" included (section 8.5), and any use that
  puts the software under an open-source licence (section 8.8). The product terms allow it as part of a product, under conditions that a public image cannot make sure of. So the image has none of it, nor NPP, which only this needs.
- **OpenUpscale itself** is under the AGPL, which by itself does not allow passing it on in one program with libraries whose source is closed. Its
  [additional permission](../LICENSE-EXCEPTION.md) allows that for NVIDIA's libraries, for Intel's MKL, which PyTorch's builds contain, and for the old OpenSSL in OpenCV's builds.
- **FFmpeg inside Python.** The usual PyAV package calls its FFmpeg LGPL, and yet links it to x264 and x265, which are GPL. The GNU project holds that parts made to run together in one address
  space are [almost surely one program](https://www.gnu.org/licenses/gpl-faq.html#MereAggregation), and nobody but their authors could allow these beside NVIDIA's. So
  [the image](../runner/public.Dockerfile) builds PyAV on an FFmpeg under the LGPL 2.1, without them. NVENC is in the driver, and FFmpeg needs only free headers for it. Its source is in the image, in `/opt/ffmpeg/share/source`.
- **The `ffmpeg` program** of Ubuntu is GPL, with x264 and x265. It is a program of its own: it is started, and gets files or a pipe.

`scripts/release/check_image.py` looks through every layer of the image before a release, and refuses a library of NVIDIA's that is not on the list, and GPL code that Python can load. No release is uploaded without it.

## Where to read them

NVIDIA's terms for what you accept: [TensorRT](https://docs.nvidia.com/deeplearning/tensorrt/latest/reference/sla.html), [NPP, with CUDA](https://docs.nvidia.com/cuda/eula/index.html), and `nvidia-vfx`:
[software licence](https://www.nvidia.com/en-us/agreements/enterprise-software/nvidia-software-license-agreement/) and
[product terms](https://www.nvidia.com/en-us/agreements/enterprise-software/product-specific-terms-for-ai-products/).

Each package in the worker has its own text beside it:

```bash
docker run --rm --entrypoint sh davidamacey/openupscale-worker -c 'ls /opt/venv/lib/python3.12/site-packages/*.dist-info/licenses /opt/ffmpeg/share/licenses'
```

Ubuntu's packages in the worker, the `ffmpeg` program with x264 and x265 among them, are unchanged. `dpkg-query -W` in the image lists their versions, and their sources are at
[Launchpad](https://launchpad.net/ubuntu/+source/ffmpeg), under each package's name. The source of the FFmpeg in the published api image is that of
[Alpine Linux](https://gitlab.alpinelinux.org/alpine/aports/-/tree/master/community/ffmpeg).

## Models

Weights are downloaded on request from their authors and are in no image and not in this repository. Source, licence and checksum of each file are in
[models/manifest.tsv](../models/manifest.tsv) and on the app's **Models** and **Settings** pages. Some need the author to be named when you pass on what you made.
