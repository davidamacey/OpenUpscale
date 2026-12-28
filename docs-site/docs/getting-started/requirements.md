# Requirements

| What | Why |
| --- | --- |
| Linux | the scripts are Bash, and the containers use the NVIDIA runtime |
| an NVIDIA graphics card and its driver | the models and the video encoder run on it |
| Docker with the [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html) | every model runs in a container, without network access |
| `ffmpeg` and `ffprobe` | reading files, motion detection, and joining sound and picture |
| about 15 GB of free disk, or 25 GB to build the images | the images and weights; finished videos come on top |

Setup installs none of the first four, since they need administrator rights. It says which one is missing and how to add it.

## Graphics memory

- The web app starts work on a card only while 5 GB of its memory are free. The [Settings page](../web-app/settings.md) changes that.
- SeedVR2 needs 22 GB (3B) or 26 GB (7B) free. No other model has a stated minimum. [All models](../models/catalogue.md) says what each needs.
- A model of your own is accepted if it needs no more than 4.5 GB.

## Encoding

Every card with NVENC writes HEVC. AV1 on the card needs an RTX 40 or newer. `./openupscale.sh encoders` tries what yours can do. Without a working NVENC, the processor encodes with x265 or x264.

## Disk space

- The command line checks for space before it starts a file.
- The web app starts no video while less than 10 GB are free in the output folder.
- Keep `WORK_DIR` on a fast disk: blind rounds keep lossless pictures there until they are rendered and graded.
