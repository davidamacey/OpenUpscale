# Way ahead

As of 2026-12-24. Details: [audit](audit-2026-12-24.md) (IDs below) and
[model research](research/models-2026-12.md). No GPU work has been done on the current code.

## Stage 1: make results trustworthy (no GPU)

| Step | Audit | Why first |
| --- | --- | --- |
| Check every output (length, frames, streams) before naming it | B2 | catches whatever else goes wrong |
| One normalise step before the engine: constant rate or kept timestamps, rotation, colour, streams mkv accepts | D1, D2, D3, E1 | audio sync, phone video, colour; affects any comparison |
| Fix motion detection on lossy telecine, with lossy test clips | C1, C2 | wrong on the library's usual codec |
| Camcorder and phone formats; name collisions; aspect override | A3, A4, D4 | needed for your own videos |
| Encoder follows `--gpu`; preview start; skip HD sources; `flock` per output | A5 to A10 | safe batch runs on three cards |

## Stage 2: add the engines (GPU needed to verify)

One small Python runner in its own image (PyAV, Spandrel, `nvidia-vfx`), with Lanczos as the control:

1. 2xLiveActionV1_SPAN.
2. NVIDIA Video Super Resolution (not below 360 lines; keep its timings private, per its licence).
3. RealESRGAN_x2plus and `realesr-animevideov3`.
4. SeedVR2 in a separate container, for short damaged clips only.

The runner also settles most of stage 1's timing, rotation and colour items, so build those into it rather than twice
in bash.

## Stage 3: test on your material

Short clips of each kind: live-action sitcom, black and white, cartoon, a show (mixed sizes), a DV or camcorder
clip, a phone clip. Blind ranking, then one full episode per kind, then batch.

## Later

The web app ([design](design/app_plan.md)).
