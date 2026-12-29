# Licences

OpenUpscale is under the [AGPL 3.0](../LICENSE). It uses software and models of others, which keep their own licences; the short list is in [NOTICE](../NOTICE). This page says what
the published images hold and under whose terms. It is what we read and concluded on 28 December 2026, not legal advice.

- `openupscale-api` and `openupscale-frontend`: the app and the page, Python, nginx and FFmpeg from Alpine Linux; in the api also libheif, libvips and ExifTool.
- `openupscale-worker`: the app, PyTorch with NVIDIA's CUDA libraries, TensorRT, NPP, `nvidia-vfx`, FFmpeg, libheif, libvips and ExifTool.

## NVIDIA's parts need your yes

NVIDIA's terms bind whoever uses its software. The worker holds TensorRT, NPP and `nvidia-vfx` in `/opt/nvidia`, where no program finds them until you have said yes to those
terms. Read them ([links](#where-to-read-them)), then either answer setup's question, or run

```bash
./setup-openupscale.sh --accept-nvidia-license
```

or, with plain `docker compose`, set one line in `.env` and start the app again:

```bash
NVIDIA_LICENSE_ACCEPTED=yes
```

Nothing but a plain `yes` counts, and `--yes` of setup does not. Without it `vsr` and `vsr-ultra` do not run, and the other models run in PyTorch, which is slower for most. To take it
back, write `no` and start again. The image you pull holds the parts either way.

## Why the image holds them

What the licences say, and where we had to judge. The texts inside the packages are in the image, in the `licenses` folder of each package.

- **CUDA libraries that PyTorch needs, and NPP.** The CUDA Toolkit EULA lets an application with its own material functionality ship the files of its Attachment A (sections 1.1.2 and 2.6 of
  [the text for 12.6](https://docs.nvidia.com/cuda/archive/12.6.3/eula/index.html)). The supplements of cuDNN, [cuSPARSELt](https://docs.nvidia.com/cuda/cusparselt/license.html) and
  [NVSHMEM 3.4.5](https://github.com/NVIDIA/nvshmem/blob/v3.4.5-0/License.txt) allow their runtime files (section 2 of each). NCCL is under the BSD licence, CV-CUDA under Apache 2.0.
  These libraries are part of the program and stay under NVIDIA's terms: you may not take them out and pass them on by themselves, take them apart or change them.
- **TensorRT.** There are two texts, and they differ. The [SDK licence NVIDIA publishes](https://docs.nvidia.com/deeplearning/tensorrt/latest/reference/sla.html) makes "the runtime files .so and .dll"
  distributable (TensorRT supplement, section 2), inside an application that adds its own material functionality and alone uses them (section 1.2). The text inside the Python package is
  narrower: its section 12.1 names only `libnvinfer` and `libnvinfer_plugin`, and building an engine for your card needs the other libraries too. We go by the published one.
- **`nvidia-vfx`.** The package comes under NVIDIA's [software licence](https://www.nvidia.com/en-us/agreements/enterprise-software/nvidia-software-license-agreement/) with the
  [product terms for AI products](https://www.nvidia.com/en-us/agreements/enterprise-software/product-specific-terms-for-ai-products/). These allow it to be distributed as part of a product that
  adds value of its own, with its users bound by the terms, and otherwise forbid putting it in public repositories (section 8.5). We take OpenUpscale to be such a product. Neither text names
  `nvidia-vfx`, and both are written around NVIDIA's paid AI products, so this is the least certain of our readings.
- **Intel's MKL** is part of PyTorch's builds, under the Intel Simplified Software License. **OpenSSL** 1.1.1 is part of OpenCV's builds.
- **FFmpeg inside Python.** The usual PyAV package calls its FFmpeg LGPL, and yet links it to x264 and x265, which are other people's GPL code. So
  [the image](../runner/public.Dockerfile) builds PyAV on an FFmpeg under the LGPL 2.1, without them. NVENC is in the driver, and FFmpeg needs only free headers for it. Its source is in the image, in `/opt/ffmpeg/share/source`.
- **The `ffmpeg` program** of Ubuntu is GPL, with x264 and x265. It is a program of its own: it is started, and gets files or a pipe. Where the card has no encoder, it encodes with them.

`scripts/release/check_image.py` looks through every layer of the image before a release. It refuses a library of NVIDIA's that is not on its lists, TensorRT, NPP or `nvidia-vfx` anywhere but
in `/opt/nvidia`, and GPL code that Python can load. No release is uploaded without it.

## Uploads and downloads

- [tuspyserver](https://github.com/edihasaj/tuspyserver) (MIT) in the api and [Uppy](https://github.com/transloadit/uppy) (MIT) with [tus-js-client](https://github.com/tus/tus-js-client) (MIT)
  in the page speak the [tus protocol](https://tus.io/protocols/resumable-upload).
- [zipstream-ng](https://github.com/pR0Ps/zipstream-ng) (LGPL 3.0) makes the zip of a batch. It is an unchanged Python package in the api image, where you can replace it.

## Photos

- **HEIC** is read with [pillow-heif](https://github.com/bigcat88/pillow_heif) (BSD-3-Clause) on [libheif](https://github.com/strukturag/libheif) and
  [libde265](https://github.com/strukturag/libde265) (LGPL 3.0). The usual pillow-heif package brings x265 with it, GPL code that Python would load. So
  [the worker](../runner/build_photo_libs.sh) builds libheif and libde265 with a decoder and no encoder, and pillow-heif on them. Their licences and, as the LGPL asks,
  their source are in the image, in `/opt/heif/share`. The api image takes both from Alpine Linux, where the x265 part of libheif is a package of its own, which is not
  installed.
- **libvips** reads and writes the other formats. It comes in the [pyvips-binary](https://github.com/kleisauke/pyvips-binary) package, as published by its authors, with
  the libraries it needs inside, under the LGPL 3.0 or later. What is in it, and its source: [libvips-packaging](https://github.com/kleisauke/libvips-packaging). Its Python
  part, [pyvips](https://github.com/libvips/pyvips), is under the MIT licence.
- **ExifTool** keeps the metadata of a photo. It is a program of its own, under the same terms as Perl (Artistic or GPL). The worker holds its author's release, unchanged, in `/opt/exiftool`: it is Perl, so what runs is the source ([exiftool/exiftool](https://github.com/exiftool/exiftool)).

## Where to read them

NVIDIA's terms for what you accept: [TensorRT](https://docs.nvidia.com/deeplearning/tensorrt/latest/reference/sla.html), [NPP, with CUDA](https://docs.nvidia.com/cuda/eula/index.html), and `nvidia-vfx`:
[software licence](https://www.nvidia.com/en-us/agreements/enterprise-software/nvidia-software-license-agreement/) and
[product terms](https://www.nvidia.com/en-us/agreements/enterprise-software/product-specific-terms-for-ai-products/).

Each package in the worker has its own text beside it:

```bash
docker run --rm --entrypoint sh davidamacey/openupscale-worker -c 'ls -d /opt/venv/lib/python3.12/site-packages/*.dist-info/licenses /opt/nvidia/*.dist-info/licenses /opt/ffmpeg/share/licenses /opt/heif/share/licenses'
```

Ubuntu's packages in the worker, the `ffmpeg` program with x264 and x265 among them, are unchanged. `dpkg-query -W` in the image lists their versions, and their sources are at
[Launchpad](https://launchpad.net/ubuntu/+source/ffmpeg), under each package's name. The source of the FFmpeg in the api image is that of
[Alpine Linux](https://gitlab.alpinelinux.org/alpine/aports/-/tree/master/community/ffmpeg).

## Models

Weights are downloaded on request from their authors and are in no image and not in this repository. Source, licence and checksum of each file are in
[models/manifest.tsv](../models/manifest.tsv) and on the app's **Models** and **Settings** pages. Some need the author to be named when you pass on what you made.

### Photo models and whom to name

These models are under a Creative Commons licence that asks you to name the author when you pass on pictures or videos made with them. Copy the line of the model you used. A photo result names its model in its file name and metadata; a video result does not, so note it yourself.

| Model | Line to copy | Licence |
| --- | --- | --- |
| `webphoto` (photos and video) | [4xNomosWebPhoto_RealPLKSR by Philip Hofmann, CC-BY-4.0](https://huggingface.co/Phips/4xNomosWebPhoto_RealPLKSR) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `bhi-dat2` | [4xBHI_dat2_real by Philip Hofmann, CC-BY-4.0](https://huggingface.co/Phips/4xBHI_dat2_real) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `dejpg` (cleaning, `--clean jpeg`) | [1xDeJPG_realplksr_otf by Philip Hofmann, CC-BY-4.0](https://huggingface.co/Phips/1xDeJPG_realplksr_otf) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `text2hd` | [2x_Text2HD_v.1-RealPLKSR by starinspace, CC-BY-SA-4.0](https://github.com/starinspace/StarinspaceUpscale) | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/): a changed model needs the same licence |
| `bhi-dat2-clean` (on trial) | [4xBHI_dat2_multiblur by Philip Hofmann, CC-BY-4.0](https://huggingface.co/Phips/4xBHI_dat2_multiblur) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `hfa2k` (on trial) | [4xHFA2k by Philip Hofmann, CC-BY-4.0](https://github.com/Phhofm/models/releases/tag/4xHFA2k) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |

A photo cleaned with `--clean jpeg` used two models: name both. The other photo models are under Apache 2.0, BSD 3-Clause or MIT, which ask nothing of the pictures.

## Pictures on the documentation site

The sample pictures are parts of a photograph by Louise Rosskam, FSA/OWI Collection, [Library of Congress](https://www.loc.gov/item/2017764717/) (no known restrictions). The pictures of the web app show copies, cropped and reduced, of:

| What | Maker and source | Terms |
| --- | --- | --- |
| Big Buck Bunny, an excerpt, reduced and encoded again | (c) copyright 2008, Blender Foundation, [www.bigbuckbunny.org](https://www.bigbuckbunny.org) | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) |
| A Trip Down Market Street, an excerpt | Miles Brothers, 1906, [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:A_Trip_Down_Market_Street_(1906).webm) | public domain |
| Shop in Pie Town, New Mexico | Russell Lee, 1940, [Library of Congress](https://www.loc.gov/item/2017877751/) | no known restrictions |
| Model T Ford, Cook, Minnesota | Russell Lee, 1937, [Library of Congress](https://www.loc.gov/item/2017735819/) | no known restrictions |
| Farmland in the Catskill Mountains | John Collier Jr., [Library of Congress](https://www.loc.gov/item/2017878578/) | no known restrictions |
| Dog near Fort Kent, Maine | John Collier Jr., 1942, [Library of Congress](https://www.loc.gov/item/2017823546/) | no known restrictions |
| Log farmhouse, Roanoke County, Virginia | Frances Benjamin Johnston, 1900, Library of Congress, [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Log_farmhouse,_Roanoke_County,_Virginia_LCCN96505728.jpg) | public domain |
| Lighthouse, Dunkirk | Photochrom Print Collection, Library of Congress, [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:The_lighthouse,_Dunkirk,_France-LCCN2001698121.jpg) | public domain |
