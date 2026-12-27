# Models, containers and scripts (checked 2026-12-24)

## On this machine

| What | Where | Made for | Wired into `openupscale.sh` |
| --- | --- | --- | --- |
| `realesr-animevideov3.pth` (4x) | model store | animation, fast | yes, `anime` (default) |
| `RealESRGAN_x4plus.pth` (4x) | model store | general pictures, very slow | yes, `x4plus` |
| `seedvr2_3b_fp16.safetensors`, `seedvr2_7b_fp16.safetensors` | model store | short, badly damaged scenes; very slow, 22 or 26 GB of graphics memory | yes, `seedvr2-3b` and `seedvr2-7b`, in ComfyUI's code |
| `realesrgan-plus-anime` (4x) | video2x image | anime stills | no |
| Real-CUGAN (2x to 4x, several denoise levels) | video2x image | anime | no |
| Anime4K shaders | video2x image | anime, very fast | no |
| RIFE | video2x image | frame interpolation, not upscaling | no, and not wanted |
| LTX 2.3 / 2.5 latent upscalers | NAS model store | LTX's internal latents | no: a file would need encoding into latents first; untested |

Docker images: `openupscale-runner` runs every engine but SeedVR2, `openupscale-seedvr` that too (both
`scripts/build_runner.sh`); the video2x image is no longer
used. A generic PyTorch CUDA image and
several FFmpeg images are also present.

## Not on this machine yet

| Candidate | Best for | How it would run | Catch |
| --- | --- | --- | --- |
| [2xLiveActionV1_SPAN](https://openmodeldb.info/models/2x-LiveActionV1-SPAN) | live-action SD with compression damage | [Spandrel](https://github.com/chaiNNer-org/spandrel) (trtvideo later: one engine per frame size) | Apache-2.0 since 2026-07-31; not for VHS; does not denoise |
| [RealESRGAN_x2plus](https://github.com/xinntao/Real-ESRGAN) | general 2x control | Spandrel | heavy |
| [Where On Earth](https://openmodeldb.info/models/2x-Where-On-Earth-Upscale-Small) | mixed DVD footage | Spandrel | no ncnn build found |
| [FlashVSR](https://github.com/OpenImagingLab/FlashVSR) | faster temporal restoration | own code | tested by its authors on other cards |
| [LTX-2.3 Pixel Spatial Upscaler](https://huggingface.co/Lightricks/LTX-2.3-22b-IC-LoRA-Pixel-Spatial-Upscaler) | one favourite scene, creative version | ComfyUI with the 22B base model | invents detail; gated download; LTX-2 licence; base model is on the NAS, this adapter is not |
| [HunyuanVideo 1.5 SR](https://github.com/Tencent-Hunyuan/HunyuanVideo-1.5) | research only | its own pipeline, from latents | needs a round trip through its encoder |
| NVIDIA Video Super Resolution | fast bulk | `nvidia-vfx` | unverified on these cards; 360 lines recommended minimum ([notes](research/nvidia.md)) |

Integration order, routes, weight links and licences: [research/models-2026-12.md](research/models-2026-12.md).

## Scripts

| Script | Does | Uses a GPU |
| --- | --- | --- |
| `scripts/inventory.py` | reads every file's header into a CSV and summary | no |
| `openupscale.sh info` | motion type of one file | no |
| `openupscale.sh compare` | blind comparison of engines on one excerpt | yes, `lanczos` for resizing and encoding only |
| `openupscale.sh preview` / `upscale` | one sample / files and folders | yes |
| `scripts/gpu_smoke.sh` | each wired GPU engine on a generated clip | yes |
| `third_party/tv-restoration-lab/` | scan, timed bench, blind-review sheets | partly |
