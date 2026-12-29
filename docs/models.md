# Models, containers and scripts (checked 2026-12-29)

## Speed and size

Measured on 27 December 2026 on one RTX A6000: live action of 640x480 to 1440x1080, HEVC on the card, Balanced. Each figure is the middle of three whole runs of `./openupscale.sh upscale`.

| Model | Whole run, pictures a second | Loop, pictures a second (range) | Start | Graphics memory | File, an hour |
| --- | --- | --- | --- | --- | --- |
| `lanczos` (plain resize) | 102.6 | **186.1** (175.2 to 191.5) | 3 s | 0.4 GB | 1.7 GB |
| `span` | 60.5 | **92.9** (90.3 to 95.4) | 4 s | 2.1 GB | 2.0 GB |
| `anime` | 56.0 | **79.6** (46.4 to 84.4) | 4 s | 1.6 GB | 1.6 GB |
| `general` | 30.6 | **36.0** (35.6 to 36.0) | 4 s | 1.6 GB | 2.0 GB |
| `x2plus` | 9.3 | **10.0** (6.1 to 10.2) | 6 s | 2.6 GB | 1.9 GB |
| `x4plus` | 1.4 | **1.6** (1.6 to 1.6) | 9 s | 12.5 GB | 2.4 GB |

- **Whole run** is what you wait for: starting, copying the sound, and the checks at the end. Most of the difference is the same few seconds for a long video, which therefore comes near the speed of the loop. The very first run of a model on a card also builds its engine, once.
- **The loop** is reading, enlarging and encoding at once, after the first pictures.
- `x4plus` was timed on a clip of 277 pictures (10 s), the others on 2010. So the start weighs much more in their whole runs, and their sizes are from another clip.
- The size is that of the finished file with its sound. It follows the picture: more detail and noise take more room.
- The machine was shared: other programs used its processors (load 25 to 58 on 48 threads), and now and then the card: the slowest runs of `anime` and `x2plus` were disturbed. The fast models gain most from a quiet machine. On a quieter one the loop made 105 pictures a second with `span`, 95 with `anime`, 40 with `general`, 11 with `x2plus` and 1.5 with `x4plus`.
- The two NVIDIA models (`vsr`, `vsr-ultra`) have no row here. They work and passed the same checks. NVIDIA's licence does not let their timings be passed on: measure your own with `scripts/bench.py`.
- A model of your own runs in PyTorch in full precision. SPAN added that way made 32 pictures a second in the loop, a third of the built-in `span`, with the same picture.
- 720p and 2160p with `span`: 103 and 54 pictures a second in the loop, from one run each.

## What was checked

`scripts/media_matrix.py` made each of these from real videos and looked at the whole file: every picture decoded, the number of pictures, size, shape, colour tags, length, sound against picture, tracks with their languages, and chapters. Every picture was also compared with a plain resize of the same moment, to find black, torn or misplaced ones. A picture of each was looked at by eye.

| What | Cases | Result |
| --- | --- | --- |
| Models | all ten, and one added with `add-model` | pass |
| Codecs | `hevc`, `h264`, `av1`, `av1-cpu` at Best, Balanced and Smaller; 8 and 10-bit; MKV and MP4 | pass; `av1` writes HEVC on this card, and says so |
| Clean-up | each of the four filters, all four together, grain with 10-bit AV1 | pass |
| Shape and size | 720, 1080 and 2160 lines; `--aspect` 4:3 and 16:9; pixels that are not square (DVD, PAL and NTSC, MPEG-1) | pass |
| Interlaced | PAL DVD, and an MPEG-2 recording at 480x480 | pass after a fix: four of six episodes of one drawn DVD series were taken for progressive |
| Telecined film | MPEG-4 AVI, H.264 MP4, NTSC DVD | pass |
| Files | AVI, MKV, MP4, MPG; uneven frame times; two sound tracks; two DVD subtitle tracks with chapters | pass |
| Trimmed MP4 | cut without encoding, as phones do | pass after a fix: such a file was refused at the end |
| Web app | a job per codec, a preview with four versions, a blind round of six models, pause, move, cancel, try again, a season and a show counted before queueing | pass; the app refuses `av1` when no card can encode it |
| Whole episodes | through the web app's queue: 25 minutes with `general` (36,839 pictures), 25 minutes of telecined film and 22 minutes of 624x350 with `span` | pass after two fixes: film with packets that hold no picture lost its time and was refused |
| An RTX 3080 Ti, 12 GB | every model, each on 10 s of film | pass. `x4plus` fits, at about the A6000's speed |
| Two cards at once | two RTX A6000 (`--gpu 0,2`): five videos, a preview, a cancelled and a repeated job | pass: one video on each card, the preview went before the waiting ones, the cancelled job left no file |
| Installation | from a fresh clone, beside a running installation, with a video through its queue; `scripts/backup.sh` and `--restore` there with another installation's database | pass, the same number of rows in every table |

### Films with packets that hold no picture

XviD and DivX store a packet of a few bytes where nothing changes. Four of 24 sampled NTSC episodes lacked 1 to 11 seconds of pictures in this way, and 2 of 40 other files 8 and 35 %. Until 27 December 2026 such NTSC film came out with the picture ahead of the sound: by up to 2 seconds unseen, and refused above that. Upscales of NTSC film (`motion: ivtc` in the log) from AVI files that were made before are worth making again if the sound is late. Now the picture before is repeated there.

### Not tested

- AV1 on a card that has it. No card of this machine does (RTX 40 and newer have it), so its quality numbers are derived from HEVC's. AV1 on the processor (`av1-cpu`) is tested.
- The figures above on another card than the RTX A6000, three cards at once, and a whole season in one go.
- Whether the pictures are good. That takes eyes: [how to compare](testing.md). What instruments say: [quality.md](quality.md).
- A file whose field order changes half way is still taken for progressive (one was found). Set `--motion` by hand for it.

## Photo models

What [photos](photos.md) are made with. Setup downloads these with the video models, of which `x4plus`, `x2plus`, `general`, `span` and `anime` serve photos too.

| Model | Enlarges | Download | For | Watch out for |
| --- | --- | --- | --- | --- |
| `x4plus` (default) | 4x | 67 MB | camera and phone photos, old scans | can invent texture |
| `webphoto` | 4x | 30 MB | photos from the web: noise, slight blur, compression | faint ghost rings on heavily compressed JPEGs; a blurred photo stays soft |
| `bhi-dat2` | 4x | 140 MB | one photo that matters | about seven times the work of `webphoto` |
| `anime6b` | 4x | 18 MB | drawings and stills of animation | paints over skin, wood and fabric |
| `text2hd` | 2x | 30 MB | printed text | very small text, and anything that is not text |
| `general` | 4x | 5 MB | noisy sources | makes film photographs look painted |
| `dejpg` (`--clean jpeg`) | cleans | 29 MB | strong JPEG blocks and ringing | takes fine detail from undamaged photos |
| `scunet` (`--clean noise`) | cleans | 72 MB | the noise of an old digital camera | takes film grain and fine texture with it |
| `public2x` (on trial) | 2x | 30 MB | blur, compression, sharpening halos | over-sharpens foliage |
| `bhi-dat2-clean` (on trial) | 4x | 140 MB | clean photos that are only small | over-sharpens foliage |
| `hfa2k` (on trial) | 4x | 33 MB | modern animation | not for photos |
| `fbcnn` (on trial, cleaning) | cleans | 288 MB | JPEG blocks, whose strength it estimates | takes fine detail from undamaged photos |

Setup does not download the models on trial: the **Models** page or `scripts/fetch_models.sh photo-trial` does. No photo model has been compared in a blind test yet, so the default is a starting point, not a result. The remarks on `webphoto`, `general`, `public2x` and `bhi-dat2-clean` are from a few photos looked at on 29 December 2026. Photo speeds are not published: they have only been measured on a busy machine. Measure your own with `scripts/photo_bench.py`.

## On this machine

| What | Where | Made for | Wired into `openupscale.sh` |
| --- | --- | --- | --- |
| `realesr-animevideov3.pth` (4x) | model store | animation, fast | yes, `anime` (default) |
| `2xLiveActionV1_SPAN_490000.pth` (2x) | model store | live action with compression damage, fast | yes, `span` |
| `realesr-general-x4v3.pth` (4x) | model store | noisy sources | yes, `general` |
| `RealESRGAN_x2plus.pth` (2x) | model store | general pictures, slow | yes, `x2plus` |
| NVIDIA Video Super Resolution | runner image | compressed video of at least 360 lines | yes, `vsr` and `vsr-ultra` ([notes](research/nvidia.md)) |
| `RealESRGAN_x4plus.pth` (4x) | model store | general pictures, very slow | yes, `x4plus` |
| `realesrgan-plus-anime` (4x) | video2x image | anime stills | no |
| Real-CUGAN (2x to 4x, several denoise levels) | video2x image | anime | no |
| Anime4K shaders | video2x image | anime, very fast | no |
| RIFE | video2x image | frame interpolation, not upscaling | no, and not wanted |
| LTX 2.3 / 2.5 latent upscalers | NAS model store | LTX's internal latents | no: a file would need encoding into latents first; untested |

Docker images: `openupscale-runner` runs every engine (`scripts/build_runner.sh`); the video2x image is no longer
used. A generic PyTorch CUDA image and
several FFmpeg images are also present.

## Not on this machine yet

| Candidate | Best for | How it would run | Catch |
| --- | --- | --- | --- |
| [Where On Earth](https://openmodeldb.info/models/2x-Where-On-Earth-Upscale-Small) | mixed DVD footage | Spandrel | no ncnn build found |
| [FlashVSR](https://github.com/OpenImagingLab/FlashVSR) | faster temporal restoration | own code | tested by its authors on other cards |
| [LTX-2.3 Pixel Spatial Upscaler](https://huggingface.co/Lightricks/LTX-2.3-22b-IC-LoRA-Pixel-Spatial-Upscaler) | one favourite scene, creative version | ComfyUI with the 22B base model | invents detail; gated download; LTX-2 licence; base model is on the NAS, this adapter is not |
| [HunyuanVideo 1.5 SR](https://github.com/Tencent-Hunyuan/HunyuanVideo-1.5) | research only | its own pipeline, from latents | needs a round trip through its encoder |

Integration order, routes, weight links and licences: [research/models-2026-12.md](research/models-2026-12.md).

## Scripts

| Script | Does | Uses a GPU |
| --- | --- | --- |
| `scripts/inventory.py` | reads every file's header into a CSV and summary | no |
| `openupscale.sh info` | motion type of one file | no |
| `openupscale.sh compare` | blind comparison of engines on one excerpt | yes, `lanczos` for resizing and encoding only |
| `openupscale.sh preview` / `upscale` | one sample / files and folders | yes |
| `openupscale.sh photo` | [photos](photos.md) | yes |
| `scripts/gpu_smoke.sh` | each wired GPU engine on a generated clip, and two on a photo | yes |
| `scripts/photo_bench.py` | speed of the photo models by size and format | yes |
| `scripts/media_matrix.py` | every model, codec, option and kind of source on real clips, each file checked in full | yes |
| `scripts/bench.py` | speed of the models side by side | yes |
| `scripts/quality.py` | how near each model comes to a good picture that was made small and damaged | yes |
| `scripts/codec_quality.py` | size, speed and loss of every codec and quality word | yes |
