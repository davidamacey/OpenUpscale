# NVIDIA options (checked 2026-12-24)

| Product | Upscales video files? | Note |
| --- | --- | --- |
| DLSS Super Resolution | **No** | A game-rendering feature: it needs motion vectors and depth from the engine, which a video file does not have ([NVIDIA DLSS](https://developer.nvidia.com/rtx/dlss)). Not a candidate. |
| Video Super Resolution in [`nvidia-vfx`](https://pypi.org/project/nvidia-vfx/) (Maxine VFX) | Yes | Python on Linux; [bindings guide](https://docs.nvidia.com/maxine/vfx-python/latest/index.html). Up to 4x, also denoise and deblur modes. **Candidate.** |
| [RTX Video SDK](https://developer.nvidia.com/rtx-video-sdk) | Yes, inside an application | For building into a player or app. Second choice for this batch work. |
| ComfyUI [RTX nodes](https://github.com/Comfy-Org/Nvidia_RTX_Nodes_ComfyUI) | Yes | The same engine inside ComfyUI. |
| NVDEC / NVENC, `scale_cuda` in FFmpeg | Decode, encode, plain resize | Speed only; adds no detail. NVENC is already used for output. |

## Fit with this machine

- The `nvidia-vfx` 0.2.1.0 package page lists Turing and Ampere or newer on Linux and drivers 580.82+ (among
  other branches). Our A6000 and 3080 Ti cards are Ampere and the driver on 2026-12-24 was 580.126.20.
- NVIDIA's VFX SDK guide names a narrower set of server cards, but it runs on ours (2026-12-26, `scripts/gpu_smoke.sh`).
- A [reported bug](https://github.com/Comfy-Org/ComfyUI_Nvidia_VFX_Nodes/issues/39) gave all-black frames on
  Linux with an older wheel: check pixel values, not just the exit code.
- It is proprietary. Read its licence terms before any redistribution.

It is built to be very fast, so it is the obvious thing to try for bulk work. How it looks on low-bitrate XviD
is for the blind rounds to say. Integrated since: `--model vsr` and `vsr-ultra`.

## Update 2026-12-24

See [models-2026-12.md](models-2026-12.md), section 2. Changes to the above: the RTX Video SDK is Windows only,
so it is not an option here; the black-output bug is also present in wheel 0.2.0.0 (reports are on Blackwell cards);
360 lines is the recommended minimum input; each `load()` leaks host memory, so use one process per file; NVIDIA's
licence forbids giving benchmark results to third parties, so keep VSR timings out of anything public.

Also: the VSR NIM container needs an Ada or newer GPU
([support matrix](https://docs.nvidia.com/nim/maxine/vsr/1.0.10/streaming/support-matrix)), so skip it here.
[NVIDIA Image Scaling](https://github.com/NVIDIAGameWorks/NVIDIAImageScaling) and
[VFX Upscale](https://docs.nvidia.com/maxine/vfx/latest/Filters/Upscale.html) are plain sharpening scalers: optional
speed controls only.
