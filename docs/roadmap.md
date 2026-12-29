# Way ahead

The one plan for this repo, in order. Each stage ends with a gate; do not start the next one until it passes.
Evidence: [research index](research/README.md).

**Where it stands, 29 December 2026 (version 0.3.0):**

| Stage | State |
| --- | --- |
| 1 Trustworthy results | done but for one motion mode for each part of a file |
| 2 Engines | done, and more: also `general` and `x4plus`, and TensorRT for all but NVIDIA's |
| 3 Pilot | **next.** The tools are built; the blind rounds need the owner's eyes |
| 4 One season, then batch | whole episodes ran through the queue, on one card and on two at once ([what was checked](models.md#what-was-checked)); a season in one go did not |
| 5 Extras | the web app is built; SeedVR2 was tried and removed in 0.2.0 as too slow; no face pass, by choice |
| 6 Speed | done in Python: pictures stay on the card and TensorRT runs the models ([comparison](comparison.md)). Rust is not planned ([why](design/rust_engine_option.md)) |
| Photos | 0.3.0: [photos](photos.md) on the command line and in the web app, uploads and downloads. **Open:** a blind test to choose the default model ([plan](design/image_upscaling_plan.md#11-phases-and-lanes)); until then `x4plus` |

What was tested and what was not: [handover](handover.md#what-is-verified-and-what-is-not).

## Target

- 4:3 SD to 1440x1080 HEVC with no baked-in bars, 16:9 to 1920x1080; allow 960 or 720 lines when 1080 looks no
  better. No 4K from SD.
- Audio and subtitles copied. Sources never changed. Output to a new folder, never into the media folders.

## Stage 1: make results trustworthy (no GPU)

| Step | Why |
| --- | --- |
| Check every output (length, frames, streams) before naming it | catches whatever else goes wrong |
| Keep timestamps, rotation and colour right; handle streams mkv refuses (BT.601 to BT.709 for untagged SD) | audio sync, phone video, colour; affects any comparison |
| Fix motion detection on lossy telecine, with lossy test clips; then mixed film and video | wrong on the usual codec of old rips |
| Camcorder and phone formats; name collisions; aspect override | needed for home videos |
| Encoder follows `--gpu`; preview start; skip HD sources; `flock` per output | safe batch runs on three cards |

The runner in stage 2 handles timing, rotation and colour, so build those into it rather than twice in bash.

Status 2026-12-27: all of these are done except one motion mode per part of a file. Motion detection on lossy telecine is fixed and tested on generated clips. Still unreliable: fast pans in interlaced video (read as
progressive, or with the field order backwards), field-shifted film at low bitrates, mostly still film, and it has not
been checked on a range of real episodes: compare the detected motion with the picture before judging a clip.

**Gate:** tests fail on each of these defects and pass after the fix, on lossy generated clips.

## Stage 2: add the engines

One small Python runner in its own image (PyAV, Spandrel, `nvidia-vfx`), with Lanczos as the control:

1. 2xLiveActionV1_SPAN.
2. NVIDIA Video Super Resolution (not below 360 lines; keep its timings private, per its licence).
3. RealESRGAN_x2plus and `realesr-animevideov3`; VHS2HD if tape captures turn up.

The runner is how models are chosen, not the final pipeline (stage 6). Keep decode, model and encode behind
separate interfaces, and log the time each takes, so Rust has a baseline to beat.

Status 2026-12-26: the runner, the engines above, the model manifest and the build script are written; CPU tests pass
with a stand-in model. The image is built and all engines pass `gpu_smoke.sh` on card 0.

Keep `openupscale.sh` as the front end. Since 2026-12-27 the runner runs every engine and video2x is no longer used.

**Gate:** `scripts/gpu_smoke.sh` passes for every engine on each card used.

## Stage 3: pilot ([method](testing.md))

First build slices 0 and 1 of the [web app](design/app_plan.md): the stack with its mounted folders, then the blind judge. It is the real app, not a throwaway, and
is used again for every new model.

1. Motion only, no model: lock cadence, field order and geometry for each kind of source.
2. Picture: Lanczos against the engines on the same frames, judged blind.
3. Runtime and encoder settings, for the winners only.

**Gate:** a profile per kind of source that wins on held-out clips with no severe defect. Where nothing wins, keep
the plain resize.

## Stage 4: one season, then batch

1. One full episode per profile: length, sync, chapters, subtitles, playback in Plex.
2. Three at once, one per card; then test a restart, a duplicate submission and a corrupt file.
3. One whole season, then show by show in the owner's order, in a resumable queue.

**Gate:** finished hours per day measured, and output accepted by eye.

## Stage 5: exceptions and extras

- Separate passes per region: first test is a face-only pass (GFPGAN) blended at low strength over the upscaled
  frame, compared blind. Off unless the owner allows it: it can change who a person looks like and can flicker.
  Text and logos get no pass of their own; a model that garbles them loses.
- Damaged or favourite scenes: a temporal model (RealBasicVSR, SeedVR2, FlashVSR) on short clips.
- Video generators (LTX-2.3 Pixel Spatial Upscaler, HunyuanVideo SR) invent detail: optional, kept as a separate
  creative version, never the only copy.
- The rest of the [web app](design/app_plan.md): choosing per kind of source, library, queue.

## Stage 6: speed, in Rust

Superseded on 2026-12-27: the Python runner does what is asked for below except run in Rust, which is
[an option and not planned](design/rust_engine_option.md). Kept for whoever takes it up.

Owner decision, 2026-12-25: once the models are chosen and work end to end, explore Rust for ingest and processing,
with the chosen models on TensorRT, NVIDIA's own where they win, and frames kept on the GPU (NVDEC, CUDA, NVENC)
wherever possible.

- Profile the Python runner first and move the slowest stages first.
- TensorRT engines are built per GPU type, and fixed-size ones per frame size (a large collection easily has 190): test dynamic
  shapes or padding to a few sizes.
- NVIDIA VSR is already a CUDA library, so check what its C++ SDK needs (an NGC account) before planning around it.
- Filters with no GPU equivalent (film field matching) may stay on the CPU.
- Starting points: the main report, sections 9 and 13 to 15 (trtvideo, RAVE, Rust bindings, buffer handling).

**Gate:** same output as the Python runner on the pilot clips, and a measured end-to-end speed gain worth keeping.

## Cost

March 2026, one 22-minute episode with video2x: about 100 minutes, or two weeks of one GPU for a show of 200 episodes.
Now, calculated from the [measured speeds](models.md#speed-and-size) of the loop on an RTX A6000 and film at 24 pictures a second: about
6 minutes with `span`, 15 with `general` and 53 with `x2plus`. So `span` needs about a day for the 200, and `x2plus` a week.
Use slow models only where the pilot shows they earn it.

## Owner decisions still open

1. Show priority order.
2. Where output goes and how Plex sees it (replace the entry or add a version).
3. Whether face restoration is ever allowed.
