# Option: a Rust upscaling engine without Python

Status: not planned (owner decision, 27 December 2026). Recorded so it can be picked up later.

## The idea

Run decode, resize, models and encode in one long-lived Rust service with TensorRT and CUDA, so that the upscaling
container needs no Python. It could share its memory pool and request handling with an image engine.

## Can the models run in it?

TensorRT can run a network in FP32, FP16 or a mix by layer. Today only part of some models runs in TensorRT, because
their all-TensorRT FP16 and mixed builds failed the picture check (`docs/design/gpu_pipeline_plan.md`).

| Model | In a Rust engine |
| --- | --- |
| SPAN, anime, x4plus | TensorRT, as today |
| general, x2plus | TensorRT in FP32 (expected slower), or a relaxed picture limit, or a better engine build |
| Vendor SDK video upscaler | Probably, through NVIDIA's C++ SDK; check its redistribution terms |
| SeedVR2, own models | No: they need PyTorch. Keep them in an optional Python container |

The hidden AI grade also uses PyTorch and would stay in Python. Exporting a model to ONNX needs PyTorch once, so it
belongs in a build tool, not in the running container.

## What it would gain

- A much smaller image: a few GB is an estimate, against about 22 GB for today's worker.
- Less start-up time per job, because no Python is loaded.
- Little processing speed: the card does most of the work, above all for the large models.

## What would be new work

Video decode and encode, GPU resize and colour conversion, tiling of large frames, engine building and the picture
check, motion repair (today FFmpeg filters), and the job interface to the backend.

## First step if it is taken up

Build SPAN only, one video in and one out, and compare it with the Python runner on the same clip and card: pictures
per second, start-up time, image size and the picture check. Go on only if the result is clearly better.
