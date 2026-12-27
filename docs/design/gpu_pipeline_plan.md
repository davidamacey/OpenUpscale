# GPU pipeline plan: fast and accurate, for every model

Written 2026-12-26/27. Replaces the order in [pipeline_speed_plan.md](pipeline_speed_plan.md) (section 10 says what
of it still holds) and carries out [fast_pipeline_brief.md](fast_pipeline_brief.md). Packages 0 to 3 are built;
sections 16 to 18 say what building them showed, and where they differ from the text below they win.

**How to read the numbers.** "Measured" means run on card 0 (RTX A6000) for this plan, in throwaway containers from
`openupscale-runner:local`, on the 787-frame 640x480 XviD clip `results/speed/clip.avi`. The host load was 170 to
200 during the probes, so every measured speed is a **lower bound**; picture comparisons are not affected by load.
"Estimate" is arithmetic from measured parts. Probe scripts and logs: `results/speed/probes/` (git-ignored). Extra
libraries were installed into scratch folders only and removed afterwards.

## 1. Summary

1. Keep every picture on the card from decode to encode: NVDEC, CUDA tensors, TensorRT (or PyTorch, or NVIDIA VSR),
   CV-CUDA resize, NVENC, written once. No intermediate file, no second pass, no copy of the source.
2. One process per file and per card, three overlapped stages with small fixed rings, as today.
3. One worker per card, all three cards, with work admitted by free memory.
4. Every fast route has a slow reference route and a check that refuses a wrong picture. Two real faults were found
   by exactly these checks while probing (section 2, rows 6 and 9).
5. Rust is not a speed step (section 8). The work is in Python over NVIDIA's and FFmpeg's native libraries.

Order: measure, GPU output side, TensorRT, GPU decode, three cards, benchmark page, more models, temporal models.

## 2. What the probes proved

| # | Question | Result (measured) |
| --- | --- | --- |
| 1 | NVDEC against CPU decode, H.264 | bit-exact, 240 of 240 frames |
| 2 | NVDEC against CPU decode, real XviD AVI with packed B-frames | never exact, always close: min 54.2 dB, mean 57.3 dB; same 787 frames and same timestamps |
| 3 | Same, generated clips: plain, quarter-pel, MPEG quantiser, interlaced coding, MPEG-2 | min 63.9, 57.9, 59.9, 62.1, 59.7 dB |
| 4 | Same, **global motion (GMC)** | **broken and silent**: min 24.3 dB (22.2 with quarter-pel), 22 of 238 frames under 40 dB from 2 GMC frames, no warning from FFmpeg 9.1 |
| 5 | Can GMC be seen without decoding? | yes: a scan of the packets for S-VOPs found 4 and 6 in the GMC clips, 0 in the others; 5 to 55 ms a clip |
| 6 | PyNvVideoCodec 3.0.0 decoder on the same AVI | 1,500 to 1,750 fps, but **788 frames for 787** (it shows the empty packed-bitstream VOP) and **no timestamps**. Not usable for AVI |
| 7 | PyAV decode on the card, picture handed to PyTorch without a copy | 19.1.0 (our pin): `AttributeError`, the known regression ([issue 2590](https://github.com/PyAV-Org/PyAV/issues/2590)). 19.0.2: works, 1,230 to 1,360 fps with a clone of every frame |
| 8 | PyTorch tensor to `hevc_nvenc` without a CPU copy, real timestamps, MKV | works with PyAV 19.0.2 (`VideoFrame.from_dlpack`, `pix_fmt="cuda"`): 787 frames, right duration, `bt709` tag. Colour, 2x stand-in, resize to 1440x1080, NVENC p6 and mux in **one thread: 198 fps** |
| 9 | TensorRT 11.5.0.63 (`tensorrt-cu12`) beside torch 2.14.1 cu126 in our image | loads and runs. Speeds in the table below |
| 10 | One dynamic-size engine or one per frame size? | SPAN: dynamic (320x240 to 768x576, batch 1 to 4) and static both **156.2 fps** at 640x480, same build setting. Dynamic holds 1,458 MiB, static 253 MiB |
| 11 | Does batching help? | no: SPAN 70.6, 72.8, 73.4 fps at batch 1, 4, 8 (PyTorch) and 156.2, 163.5 at batch 1, 4 (TensorRT); x2plus 9.2, 9.6, 9.7. Memory doubles |
| 12 | CV-CUDA 0.20.0 resize against today's Lanczos (swscale) | `hq_resize`, Lanczos, antialias: 65.8 dB, largest difference 1 of 255, up and down |
| 13 | CV-CUDA colour conversion | **unusable for video**: its NV12 conversion is full-range only (28.1 dB, 8 code values too bright); its own docs say so |
| 14 | Colour in float on the card against today's path | differs by 1.25 code values on average. **Today's path is the wrong one**: default swscale is 1.23 darker than zimg and than swscale's accurate mode (66.10 against 67.33 and 67.34 mean) |
| 15 | CV-CUDA, PyTorch and NVIDIA VSR in one process | works |
| 16 | FFmpeg and PyTorch sharing one CUDA context | only with `options={"primary_ctx": "0", "current_ctx": "1"}` after PyTorch has started; otherwise "Primary context already active with incompatible flags" |

Model stage alone, 640x480 in, one A6000, frames per second (measured, lower bounds):

| Engine | PyTorch FP16 (today) | + `channels_last` | TensorRT FP16 | TensorRT against PyTorch FP16, same frame |
| --- | --- | --- | --- | --- |
| `span` | 70.6 | 93.9 | 164.8 (default build), 156.2 (quick build) | 64.9 dB, largest difference 1: pass |
| `anime` | 76.0 | 106.0 | 136.0 | 65.3 dB, 2: pass |
| `general` | 39.8 | 56.2 | 72.1 | 60.7 dB, **8**: fails "at most 3", look before use |
| `x2plus` | 9.2 | 11.1 | 14.8 (quick build) | **33.7 dB, 150: fails**. FP32 engine: 58.6 dB, 8, and only 1.1x |

The runner's own report understates the model stage (it does not wait for the GPU unless `--profile` is set), so
"SPAN model 3.5 s" in today's logs is not the model's real time.

## 3. Where the time goes today

From `results/speed/out/e2e-*.log` (737 timed frames, load 26 to 56):

| Engine | Runner wall | CPU x264 intermediate + colour out | Model stage is the limit? | Outside the runner |
| --- | --- | --- | --- | --- |
| `span` | 12.1 s | 11.8 s (97%) | no | 19 s |
| `anime`, `general` (4x, 2560x1920) | 31.6, 32.1 s | 31.2, 31.7 s (99%) | no | 18 to 21 s |
| `x2plus` | 81.7 s | 13.8 s | yes, 96% | 22 s |

"Outside the runner" is container start, imports, model load, the file copy and the second decode and encode. It is
most of a short clip, which is what a blind round renders. NVIDIA VSR was measured too; its licence keeps the figures private (`results/`).

## 4. Target architecture

```text
 CPU: only what has no GPU form                    one process per file, one card
┌──────────────────────────────────┐   ┌───────────────────────────────────────────────────────────────┐
│ source (read-only mount, no copy)│   │ READER thread                                                 │
│   │ demux (libavformat via PyAV) │   │  NVDEC (libavcodec hwaccel) -> NV12 on the card -> clone      │
│   ├─ video packets ──────────────┼──►│  -> RGB float, source matrix, limited range ─┐                │
│   │    route: codec, GMC scan,   │   │  [CPU route: decode, fieldmatch/decimate/    │ ring of        │
│   │    motion mode               │   │   bwdif filter graph, pinned upload]         ▼ N tensors      │
│   └─ audio, subtitles, chapters ─┼─┐ │ MODEL thread                                                  │
└──────────────────────────────────┘ │ │  TensorRT engine | PyTorch FP16 | NVIDIA VSR | temporal window│
                                     │ │                                              │ ring of        │
┌──────────────────────────────────┐ │ │ WRITER thread                                ▼ N tensors      │
│ final.mkv, written once          │◄┼─┤  checks (brightness, NaN) -> CV-CUDA Lanczos to final size    │
│ stream-copy mux in openupscale.sh│◄┘ │  -> BT.709 limited NV12 -> hevc_nvenc (frames on the card)    │
└──────────────────────────────────┘   └───────────────────────────────────────────────────────────────┘
 Fallbacks, each logged with a reason and written into the report:
   decode  nvdec -> cpu        model  tensorrt -> torch-fp16 -> torch-fp32        encode  nvenc-gpu -> nvenc-cpu -> x265
```

Decisions:

- **Decode and encode through PyAV** (FFmpeg's own NVDEC hwaccel and `hevc_nvenc`). It keeps the demuxer that
  already handles packed XviD and AVI timestamps (`in_order` in the runner stays), and the muxer. PyNvVideoCodec is
  rejected for decode (row 6) and not needed for encode (row 8).
- **Pin `av==19.0.2`** until 19.2.0 is released with the fix; then move and rerun the checks.
- **Resize with CV-CUDA** `hq_resize`. **Colour in PyTorch**, about 20 lines of float matrix maths with the
  constants of BT.601 and BT.709. This is the one piece written by hand, because no library in reach converts
  limited-range NV12 on the card (row 13); it is tested against zimg (`zscale`) and colour bars.
- **Models through TensorRT** from ONNX, driven by the TensorRT Python API on PyTorch tensors; PyTorch FP16 with
  `channels_last` is the fallback and the reference.
- **Batch size 1** for every frame-by-frame model (row 11). Do not build batch engines.
- The runner writes a **finished video-only MKV**. `openupscale.sh` then only stream-copies it together with the
  source's audio, subtitles, chapters and tags. All stream rules stay where they are tested today.
- `openupscale.sh` stays the entry point for the CLI, the queue and blind rounds. `lanczos` becomes a runner engine,
  so the control goes through the same decode, colour and encode as every model.
- **Warm runner:** `--jobs <file>` takes several inputs for one engine in one process. A round's clips and a folder
  then pay start-up once. NVIDIA VSR keeps one `load()` per process; a change of frame size starts a new process.
- The contract of the runner (arguments in, JSON progress lines and one JSON report out, ONNX and engine files with
  a JSON sidecar) is language-neutral on purpose (section 8).

## 5. Per-model plan

Engines we have:

| Engine | Runtime | TensorRT | Expected after this plan (estimate unless marked) |
| --- | --- | --- | --- |
| `lanczos` | CV-CUDA resize in the runner | none needed | limited by NVENC and the loop: about 200 fps |
| `span` | TensorRT FP16, one dynamic engine | **proven** (probe) | model 156 to 165 fps measured; whole run 120 to 150 fps against about 44 today |
| `anime` | TensorRT FP16 | **proven** (probe) | model 136 fps measured; whole run about 110 fps against about 20 today |
| `general` | TensorRT FP16 after the difference of 8 is explained, else PyTorch | converts; check fails narrowly | 56 fps (PyTorch) or 72 fps (TensorRT) |
| `x2plus` | PyTorch FP16 `channels_last` now; mixed-precision TensorRT later | converts; **FP16 engine is wrong** | 11 fps now, 13 to 15 with a passing engine. The model is the cost; two A6000s double it |
| `vsr`, `vsr-ultra` | `nvidia-vfx`, as now | not applicable (NVIDIA's own runtime) | not given: NVIDIA's licence keeps its timings private |
| video2x `realesr-animevideov3` | ncnn on Vulkan | same weights as `anime` | keep only as an outside baseline in the benchmark (67 s today) |
| video2x `realesrgan-plus` | ncnn on Vulkan | add the same weights as `x4plus` to our runner | RRDBNet at full size: slower than `x2plus`; short clips |

Worth adding (licences as published; re-read each before shipping):

| Model | Licence | Kind | TensorRT | Note |
| --- | --- | --- | --- | --- |
| RealESRGAN_x4plus (`x4plus`) | BSD-3-Clause repo | frame | likely, same recipe and same FP16 risk as `x2plus` | replaces the video2x route |
| 2x NomosUni SPAN multijpg | CC-BY-4.0 | frame, SPAN | likely (same architecture as `span`) | general photos and JPEG damage |
| 2x NomosUni compact otf medium | CC-BY-4.0 | frame, compact | likely (same as `anime`) | fast |
| 2x VHS2HD (RealPLKSR) | CC-BY-SA-4.0 | frame | unproven here | digitised tape, mainly PAL |
| Any Spandrel model the user adds | user's | frame | tried automatically; kept only if the check passes | product plan "Later C" |
| RealBasicVSR | Apache-2.0 repo, weight terms not found | temporal, both directions, in chunks | unproven (optical flow, `grid_sample`) | PyTorch FP16 in the temporal image |
| FlashVSR v1.1 tiny | Apache-2.0 | temporal, one-step diffusion, streaming | unproven | sizes in multiples of 128 (pad, never crop), 8n+1 frames, about 34 GB at 1440p: A6000 only. The one diffusion model that may do a whole episode |
| SeedVR2 3B, 7B (weights already in the manifest) | Apache-2.0 | temporal, one-step diffusion, 4n+1 frames | not feasible now (no evidence anywhere) | published 1.4 fps at 1440p on an H100: short clips only |

Excluded by licence: 2xLiveActionHeavy_ESRGAN_lite (CC BY-NC-SA), SwiftVR's current weights (research only), RVRT
(CC-BY-NC), Upscale-A-Video (S-Lab), LTX spatial upscaler (revenue cap), SRFormer.

Temporal models use the same pipe. The engine interface gains `window`, `overlap` and `lookahead`; the model thread
feeds windows instead of single frames. They live in a separate image (`runner/temporal.Dockerfile`) with their own
dependencies, only on A6000 workers, and go through the same benchmark and blind rounds.

Sources: [trtvideo](https://github.com/egor-fedorov/trtvideo) (published SPAN and x2plus TensorRT runs),
[Spandrel](https://github.com/chaiNNer-org/spandrel), [OpenModelDB](https://openmodeldb.info/models/2x-NomosUni-span-multijpg),
[FlashVSR](https://github.com/OpenImagingLab/FlashVSR), [SeedVR](https://github.com/ByteDance-Seed/SeedVR),
[RealBasicVSR](https://github.com/ckkelvinchan/RealBasicVSR), [vs-mlrt](https://github.com/AmusementClub/vs-mlrt).

## 6. Decode, motion repair and colour: what runs where

| Source or step | Where | Why |
| --- | --- | --- |
| H.264 8-bit 4:2:0, HEVC 8-bit | NVDEC | exact (row 1) |
| MPEG-4 Part 2 without GMC, MPEG-1/2 | NVDEC, after the 20-file check in WP3 | close, never exact (rows 2, 3) |
| MPEG-4 Part 2 **with** any S-VOP | CPU | NVDEC is wrong and silent (row 4). Decided per file by the packet scan before decoding |
| MS-MPEG4, DV, WMV, 10-bit, 4:2:2, anything else | CPU | no NVDEC support in the wheel (checked: `dvvideo`, `msmpeg4v3` have none) |
| Inverse telecine (`ivtc`, `match`) | CPU, PyAV filter graph inside the reader | `fieldmatch` and `decimate` have no GPU form in FFmpeg. A file that needs them is decoded on the CPU too, then uploaded from pinned memory (0.46 MB a frame) |
| Deinterlace (`bob`) | CPU `bwdif` in the same graph | known quality. NVDEC's own deinterlacer (`deint=adaptive` of the `*_cuvid` decoders) is an option only after a blind comparison |
| Rotation (phone video) | GPU, `torch.rot90` | removes the FFV1 re-encode |
| Source matrix to RGB, RGB to BT.709 | GPU, float | one rounding fewer than today; fixes the 1.2 code value loss (row 14) |
| Resize to the final size | GPU, CV-CUDA Lanczos with antialias | matches today's kernel (row 12) |
| Motion detection, demux, mux, audio and subtitles, packet scan, final `ffprobe` checks | CPU | cheap; no GPU form |

The lossless FFV1 file and the copy of the source both disappear: filters run in the reader, and the source is read
in place from its read-only mount.

## 7. Scaling: batch, streams, cards

**Measured memory** (PyTorch's own figure, 640x480): TensorRT engine 75 MiB (`anime`, `general`), 253 MiB (`span`,
static), 337 MiB (`x2plus`), 1,458 MiB (`span`, dynamic up to 4x768x576). PyTorch with cuDNN autotune: 2.1 to 3.0 GB
at batch 1, 6.1 to 6.2 GB at batch 8. The whole no-copy loop with a stand-in model: 544 MiB.

Rules, each a value in one table (`runner/costs.json`, written by the benchmark per card type, never guessed):

- **Batch:** 1 for frame models. Temporal models take their window length from the table and the free memory.
- **Dynamic engine range:** batch 1 only and sizes 240 to 576 lines, so its memory stays near the static figure.
- **Rings:** 8 frames before and 8 after the model, allocated once on the card. A full ring is the backpressure
  (the pattern of `transcribe-app/engine/crates/ot-engine-gpu/src/staging.rs`). NVDEC reuses its surfaces, so the
  reader clones each picture into its ring slot before it asks for the next one (trtvideo lost frames to this).
- **Streams per card:** 1. A second process on the same card is allowed only where the benchmark shows at least
  1.3x total frames per second for that engine and card.
  Never on the 3080 Ti.
- **Admission:** before a worker claims work it reads its card (NVML through
  [`nvidia-ml-py`](https://pypi.org/project/nvidia-ml-py/)). It claims only if free memory is at least the engine's
  need plus 2 GB and other projects use under half the card. Otherwise it leaves the row for another card and looks
  again in 30 s. Jobs carry `min_vram_mb`; FlashVSR and SeedVR2 can only be claimed by an A6000.
- **Cards:** one Celery worker per card, concurrency 1, all on the `gpu` queue. Estimate: 2.6x finished hours with
  three cards (the 3080 Ti is slower and has one NVDEC).
- **One long file over two cards** (cut at keyframes, upscale halves, join): valid for frame models only. Later, and
  only if the queue is often one file deep.

Hardware facts: A6000 has 1 NVENC and 2 NVDEC chips with no session limit; the 3080 Ti 1 and 1 with 12 sessions
([matrix](https://developer.nvidia.com/video-encode-and-decode-gpu-support-matrix-new)). NVENC HEVC 1080p on a 3090:
P5 335 fps, P7 171 fps ([note](https://docs.nvidia.com/video-technologies/video-codec-sdk/13.0/nvenc-application-note/index.html));
our P6 lies between. Faster models than that are limited by the encoder; the preset is the pilot's decision.

### Worker changes for three cards

Built 2026-12-27 (package 5), and run on two cards at once. Different from the list below: the services are
`worker`, `worker-2` and `worker-3`, chosen by `WORKER_GPU`, `WORKER_GPU_2` and `WORKER_GPU_3`; an abandoned row is
taken over after 2 minutes; one free-memory setting for all models (5 GB: the largest measured need of 3 GB and 2 GB
to spare) instead of `min_vram_mb` for each; a full card also stops taking messages, by Celery's
[queue control](https://docs.celeryq.dev/en/stable/userguide/workers.html#queues).

- `backend/app/worker/recover.py` requeues **every** running job, output and grade when any worker starts. With
  three workers a restart would run the others' work twice. Add `worker` (text, the Celery hostname) to `jobs`,
  `outputs` and `grades`, set by the claim; `recover.gpu` requeues only its own rows. A row whose worker has sent no
  heartbeat for 5 minutes is requeued by whichever worker starts next.
- `worker_state` gets one row per worker; `services/system.py` reports all of them (`GPU_WORKER` is a single name
  today).
- `docker-compose.yml`: services `worker-0`, `worker-1`, `worker-2` from one anchor, each with its `device_ids`,
  hostname `gpu<N>@%h` and health check (the pattern of `video-engine-0` and `-1` in OpenProcessor's compose).
  `WORKER_GPUS=0,2` in `.env` chooses which start.
- Blind rounds: `render_round` renders its outputs one after another on one card. Split it into one task per
  output, so three engines render at once; the round is finished by the last one. Order and timing must still not
  reach the browser (`tests/backend/test_api_blind.py`).
- The steerable queue of the [product plan](product_gap_plan.md), package 3, also wants the `worker` column: add it
  here once, and let that package build on it.

## 8. Rust

**Verdict: no Rust in the frame path now. It would not make this measurably faster, and the parts are missing.**

Evidence:

- Our loop makes about ten native calls a frame. At 165 fps a frame has 6 ms; the Python between the calls is tens
  of microseconds. The one-thread probe (row 8) already reaches 198 fps with the GPU doing the work.
- trtvideo is the same design in Python. Replacing PyTorch by direct CUDA calls changed its steady loop by 0.8%;
  gaps on the GPU stream were 0.06%; it uses 0.6 to 0.7 CPU cores (`docs/PERFORMANCE_LOG.md`).
- Missing in Rust today: a maintained TensorRT binding ([tensorrt-rs](https://crates.io/crates/tensorrt-rs) is from
  2020; [trtx](https://crates.io/crates/trtx) targets TensorRT-RTX and calls itself experimental;
  [ort](https://crates.io/crates/ort) is still a release candidate, and ONNX Runtime's CUDA 12 builds need 12.8);
  NVDEC for our codecs ([shiguredo_nvcodec](https://github.com/shiguredo/nvcodec-rs) has no MPEG-4 or MPEG-2);
  a safe wrapper for FFmpeg's CUDA frames; NVIDIA VSR, which exists for us only as a Python wheel; CV-CUDA.
- The owner's own Rust engines agree: OpenTranscribe's engine uses `cudarc` with its own kernels and keeps media in
  an ffmpeg child; OpenProcessor's v0.8.0 plan keeps the ffmpeg child ("nothing to gain without a measurement")
  and only plans a C shim for TensorRT.

Where Rust does fit, given the suite's direction: as a later **replacement of `runner/` behind the same contract**,
for one binary and shared suite crates, not for speed. The plan keeps that door open: ONNX files, engine files with
JSON sidecars, and a runner that is only arguments in and JSON out.

Rule: after WP5, on the fastest engine, measure Python's own share (wall time minus the native stages, with the
rings never empty). Over 10%: spike the loop in Rust on `cudarc` 0.19.10, FFmpeg through FFI and OpenProcessor's
planned TensorRT shim, on the same engine files. Under 10%: Rust is a suite-consistency decision for the owner.

## 9. Engines: build, cache, load

- **Export** (`runner/export_onnx.py`): Spandrel model, `fuse_span`, then `torch.onnx.export` at opset 17. The
  probes used the TorchScript exporter; it handled `pixel_unshuffle` of `x2plus` (FP32 engine within 58.6 dB).
  TensorRT 11 is strongly typed: precision comes from the ONNX graph, so FP16 means exporting the half model
  ([release note](https://docs.nvidia.com/deeplearning/tensorrt/latest/getting-started/release-notes-11/11.0.0.html)).
- **Mixed precision for RRDBNet** (`x2plus`, `x4plus`): keep the layers that overflow in FP32. Start from trtvideo's
  `prepare-onnx --precision fp16` (Apache-2.0, it publishes passing x2plus runs) and
  [Polygraphy](https://github.com/NVIDIA/TensorRT/tree/main/tools/Polygraphy) 0.53.6 to find the layers. Unproven.
- **Shapes:** one dynamic engine per model and card type (row 10). A static engine only where the benchmark shows
  the dynamic one over 10% slower.
- **Build on first use**, as the first stage of the job, shown as "preparing the model for this card (once)". SPAN
  took 31 s (quick) to 112 s (default) on a loaded host. A timing cache per card type shortens rebuilds.
- **Cache:** a new writable folder `ENGINE_CACHE_DIR` (`/engines`), not the model store, which stays read-only for
  GPU workers. Key, after OpenProcessor's (`docker/video-engine/entrypoint.sh`):
  `<weights sha12>/trt<version>-cuda<version>-<card name>-<precision>-<dyn|HxW>.plan` with a JSON sidecar: hashes,
  driver, builder settings, build seconds, and the result of the picture check. Written to a temporary name and
  renamed; `flock` on the key, so two A6000 workers do not build the same engine twice. A new TensorRT, card or
  weight file gives a new key; a maintenance task removes the least recently used above a size limit.
- Engines are tied to the TensorRT version and the card model
  ([compatibility](https://docs.nvidia.com/deeplearning/tensorrt/latest/inference-library/engine-compatibility.html)):
  build on each card type, never copy between them, never download one.
- **Load check:** an engine without a passing sidecar is not loaded. On every run the first 8 frames also go
  through PyTorch; a failed comparison deletes the engine, falls back, and says so.
- **Image:** `tensorrt-cu12` unpacks to 6.3 GB (measured). First version: accept it in the runner and worker
  images. Later, measured: full TensorRT only in a builder image, `tensorrt-lean-cu12` in the others.
- **Never TensorRT and `nvvfx` in one process** stays the rule; imports stay lazy per engine.
- Not chosen: Torch-TensorRT (2.14.0 has a cu126 wheel but pins TensorRT 11.1 and gives no portable files), ONNX
  Runtime (CUDA 13, or 12.8 and later), DALI (training-style reader, no MPEG-2), VPI (no pip package), torchcodec
  (MPEG-4 on the card unconfirmed).

## 10. Correctness: speed never changes the picture unseen

The three checks of the old plan stay, with measured thresholds:

| Check | For | Pass |
| --- | --- | --- |
| **A. Exact** | queues, threads, warm runner, NVDEC of H.264 and HEVC | `framemd5` of `--lossless` output identical |
| **B. Rounding** | FP16, `channels_last`, TensorRT | each frame against PyTorch FP32: at least 50 dB and largest difference at most 3 of 255. In the probes (against PyTorch FP16) SPAN and `anime` pass; `x2plus` FP16 (33.7 dB) and `general` (8) do not. **Never loosened** |
| **C. Visible** | NVDEC of MPEG-4 and MPEG-2, GPU colour, GPU resize, one encode instead of two | per frame at least 45 dB against the reference route on whole files; colour bars within 2 code values of **zimg**, not of default swscale; then a blind A/B in the judge |

In every run, on the card, at almost no cost: brightness shift per frame (exists), not-a-number, frames in equals
frames out, the set of timestamps unchanged, duration and audio offset, `bt709` tag. With NVDEC, the first two GOPs
are also decoded on the CPU and compared (under 40 dB: CPU route for the file, logged).

The report of every run carries `route` (`decode`, `model`, `encode`, each with a reason when it fell back). The job
stores it and the app shows it. A blind round forces one decode route for all its engines, so no engine is judged on
a different decode.

What of the old plan holds, and what does not:

| Old plan | Now |
| --- | --- |
| Output side first; fallbacks logged; VSR timings private; checks A, B, C; one worker per card after the recovery fix; DALI not used; Rust is not a speed step; never TensorRT with `nvvfx` | **holds** |
| Step 1 (threads, FP16, fused SPAN, overlap) | **done** in `runner/`; `channels_last` was missed (+23% to +41%, measured) |
| Batches 1 to 8, "0 to 30%" | **wrong**: 4% for double the memory. Batch 1 |
| CV-CUDA for resize and colour | resize yes, **colour no** |
| PyAV `from_dlpack` unverified; PyNvVideoCodec as fallback | PyAV proven on 19.0.2 with the context option; PyNvVideoCodec **rejected** for AVI |
| One static engine for each of the top sizes, built into the model store by a command | **one dynamic engine**, built on first use into a separate cache |
| TensorRT "1.2 to 2x", waits for the pilot | 1.8 to 2.3x measured for SPAN and compact; not waiting (owner, brief) |
| NVDEC for MPEG-4 "risky, small gain" | safe **without GMC** after the file check; GMC detected per file. Also removes the copy and the FFV1 pass, and takes decoding off a host whose load is often over 100 |
| Torch-TensorRT has only CUDA 13 wheels | a cu126 wheel exists; still not chosen |
| Compare colour with today's output | today's output is 1.2 code values dark; compare with zimg |

## 11. Benchmark: speed and quality side by side, in the app

- **Runner report** gains `startup_s` (import, load, engine load), `route`, and per-stage seconds as now.
- **Sampler** (`runner/sample.py`): NVML four times a second in a thread: GPU, memory, NVENC and NVDEC utilisation,
  memory used; plus CPU seconds of the process. Mean, peak and share of time above 90%.
- **Matrix** (`scripts/bench.py`): engines x routes (`legacy`, `gpu`, `gpu+tensorrt`) x the clip set (six 60 s
  clips of [testing.md](../testing.md) and the colour bars) x card types, three warm runs, median and range. A run
  is thrown away when the host load is over 48 or another process works on the card.
- **Outside baselines on the same clip and card:** video2x (both models, already wired), trtvideo (SPAN, x2plus;
  it needs progressive input and a static engine), optionally TheAnimeScripter. Targets to meet or beat: trtvideo's
  frames per second on the same clip and card within 5%, while also handling AVI, MPEG-4, interlaced video and
  BT.601, which it does not. Published reference: SPAN 720p 55.8 fps and x2plus 6.2 fps on a 3090.
- **Quality columns:** each benchmark output goes through the existing grader (`grader/`, AI grade against the
  Lanczos version) and the checks of section 10 against the reference route.
- **In the app:** table `benchmarks` (public UUID, card, engine, route, clip, fps, seconds per source minute,
  stage shares, utilisation, memory, CPU cores, grade, flags, check results, `created_at`); task
  `openupscale.benchmark` on the `gpu` queue; `GET /api/benchmarks` (cursor) and `POST /api/benchmarks`; a "Speed
  and quality" section on the Models page with one row per engine and card and a speed-against-grade chart.
  NVIDIA VSR rows show only in the owner's own app and never in exports or docs (its licence, clause 8.9). Nothing
  from it may reach a page of an unscored round.

## 12. Work packages

Rules for all: one branch each, old path deleted in the package that replaces it, light checks in the lane and one
GPU wave by the coordinator on the merged tree (`nvidia-smi` first, card booked over relay). Gates:
`.venv/bin/pre-commit run --all-files` and `--hook-stage pre-push`, `.venv/bin/pytest`, `scripts/gpu_smoke.sh` on an
A6000 and the 3080 Ti, `scripts/scan_images.sh` after an image change, `npm run check` and build for frontend
changes with the page opened in a browser. Standards: Python, shell, Docker; API, database and Svelte from WP5 on.
Every new test is seen to fail first. WP5 touches no runner file and can run beside WP1 to WP4.

| WP | What | Files | Tests | Done when (measured) |
| --- | --- | --- | --- | --- |
| **0 Measure** | `startup_s` and `route` in the report; NVML sampler; `scripts/bench.py` with the `legacy` route; `channels_last` | `runner/upscale_frames.py`, `runner/measure.py`, new `runner/sample.py`, `scripts/bench.py`, `runner/requirements.txt` | stage times add up to wall within 5% with `copy`; sampler parses a recorded NVML sequence; check B for `channels_last` | baseline table for all engines on both card types, three runs within 5% on a quiet host |
| **1 GPU output** | model output stays on the card; CV-CUDA resize; float BT.709; `hevc_nvenc` from CUDA frames; runner writes the final video; script only muxes; `lanczos` as an engine; `--jobs`; pin `av==19.0.2`, add `cvcuda-cu12==0.20.0` | `runner/` (new `colour.py`, `resize.py`, `encode.py`), `openupscale.sh` (`upscale_one`), `scripts/build_runner.sh`, `runner/Dockerfile`, `backend/worker.Dockerfile` | CPU: colour maths against zimg values for bar patches; mux keeps audio, subtitle, chapter streams (`ffprobe` equal); failure in each stage ends the run. GPU smoke: check C per engine, 3080 Ti with a 4x model | SPAN whole run on the clip at most 12 s (31 today), `anime` and `general` at most 15 s (50 to 53); no x264 or second encode left in `runner/` or `upscale_one`; bars within 2 of zimg |
| **2 TensorRT** | export, build on first use, cache, sidecar, load check; `span` and `anime` first, `general` after its difference is explained, `x2plus` mixed precision | new `runner/export_onnx.py`, `runner/trt.py`, `runner/engines.py`; `docker-compose.yml` (`ENGINE_CACHE_DIR`), `.env.example`, `scripts/doctor.sh` | CPU: cache key, atomic write and lock with a stand-in builder; a failing sidecar is refused. GPU: check B on all clips per engine and card type; corrupt engine falls back and says so | SPAN model stage at least 150 fps and whole run at least 110 fps on a quiet A6000; second run of a file builds nothing; `x2plus` either passes B on TensorRT or stays on PyTorch with the reason shown |
| **3 GPU decode** | NVDEC route table, S-VOP scan, CPU filter graph in the reader for `ivtc`, `match`, `bob`, rotation on the card, source read in place; delete the FFV1 and copy steps | `runner/` (new `decode.py`, `route.py`), `scripts/motion.sh` (filters as data), `openupscale.sh`, `scripts/inventory.py` (GMC column) | CPU: scan agrees with `ffprobe` picture types on generated GMC and plain clips; filter graph output equals the FFV1 route (`framemd5`); frame count after `ivtc` and `bob`. GPU: check A for H.264, check C on 20 whole MPEG-4 files | every one of the 20 files at least 45 dB on every frame or routed to the CPU with a reason; the GMC clip never reaches NVDEC; CPU cores per job under 1.5 for progressive sources; no `.work` copy of the source |
| **4 Rounds and warm start** | one process per engine for all clips of a round; one decode route per round | `backend/app/worker/render.py`, `openupscale.sh` | `tests/backend/test_worker_render.py`: one runner start per engine; blindness tests unchanged | a round of 4 clips x 6 engines renders at least 2x faster than before on one card |
| **5 Three cards** | `worker` column and own-rows recovery; heartbeat per worker; services per card; admission by NVML; `min_vram_mb`; one task per round output | migration (next free number), `backend/app/models.py`, `repositories/{jobs,rounds,grades,state}.py`, `worker/{recover,heartbeat,tasks,render}.py`, `services/{system,dispatch}.py`, `schemas.py`, `docker-compose.yml`, `setup-openupscale.sh` | two workers and one restart: the other's job is untouched; orphan requeued after a stale heartbeat; a full card is not claimed; query-plan test for the claim; fresh, round-trip and single-head migration tests | three files finish in parallel, one per card; a restart of one worker reruns only its file; finished source minutes per wall minute recorded for 1, 2 and 3 cards |
| **6 Benchmark in the app** | section 11: matrix with all routes and outside baselines, table, task, API, page | `scripts/bench.py`, migration, `backend/app/{schemas,models}.py`, `api/`, `services/`, `repositories/`, `worker/`, `backend/openapi.json`, `frontend/src/routes/models/` | contract and blindness tests; VSR rows absent from any export; page test | the Models page shows fps, stage shares, utilisation, memory and grade per engine and card, from a run started in the app |
| **7 More frame models** | `x4plus`, NomosUni SPAN and compact, VHS2HD; user models | `models/manifest.tsv`, `scripts/fetch_models.sh`, `backend/app/services/engines.py`, `runner/engines.py`, `docs/models.md` | manifest hashes; each engine in `gpu_smoke.sh`; licence text shipped beside each file | each new engine has benchmark rows and can enter a blind round |
| **8 Temporal lane** | window interface; separate image; RealBasicVSR, then FlashVSR tiny, then SeedVR2 on short clips | `runner/temporal.Dockerfile`, `runner/temporal/`, compose service on A6000 workers | window edges: frame count and timestamps exact with a stand-in window model on the CPU; padding to 128 never crops | a 60 s clip through each model with frame count, timestamps and memory recorded; a time estimate for a whole episode from measurement |
| **9 By measurement only** | second stream per card; one file over two cards; lean TensorRT image; NVDEC deinterlace; review copies on `h264_nvenc`; the Rust rule of section 8 | as needed | as needed | each adopted only with a benchmark row that shows its gain |

## 13. Expected gains

| Step | Effect | Standing |
| --- | --- | --- |
| `channels_last` | model stage +33% SPAN, +39% `anime`, +41% `general`, +23% `x2plus` | measured |
| GPU output, one encode | removes 97 to 99% of the runner's wall time for fast models and the second pass | parts measured (198 fps loop); whole-run 2.5 to 4x is an estimate |
| TensorRT | model stage 2.2 to 2.3x SPAN, 1.8x compact, over PyTorch FP16 | measured, model alone; in the full loop unprobed |
| NVDEC, no copy, no FFV1 | small on a quiet host; frees about one core per job and one full pass for interlaced sources | estimate |
| Warm runner | start-up paid once per engine in a round (19 s or more per clip today) | estimate |
| Three cards | 2.6x finished hours | estimate |
| One 22-minute episode (39,560 frames), SPAN, one A6000 | about 15 minutes today, about 5 after WP2 | estimate |
| Same, `x2plus` | about 75 minutes today, 45 to 60 after | estimate |

The factors overlap; do not multiply them.

## 14. Risks

- **PyAV pin.** 19.0.2 is one release back; 19.2.0 is unreleased. The runner's tests must pass on it before WP1.
- **Shared CUDA context.** The context option of row 16 is needed in every thread that opens a codec; the reader
  thread must touch PyTorch's context first.
- **Reused surfaces.** NVDEC and VSR both reuse output buffers: clone before the next call, compare all frames.
- **FP16 in RRDBNet.** May have no passing mixed-precision engine; then `x2plus` stays at PyTorch speed.
- **Dynamic engines** were measured for SPAN only; other models may lose speed and need static engines.
- **Image size** (+6.3 GB) and engine cache growth (`anime` produced a 639 MiB engine file from a 2.5 MB model).
- **Shared cards.** Another project can take memory mid-file: one retry on another card, then fail with the reason.
- **NVDEC of MPEG-4** differs slightly on every frame. If the owner sees a difference in the blind A/B, MPEG-4
  stays on the CPU and only the output side and TensorRT gains remain for MPEG-4 rips, most of an old collection.
- **Colour changes by 1.2 code values** against earlier outputs. Rounds judged before WP1 are not comparable with
  rounds after it; rerun, do not mix.
- **Licences.** VSR timings private; SPAN LiveAction is Apache-2.0 per its author while OpenModelDB still says
  non-commercial (the author's licence file is shipped in the store); CC-BY models need attribution in the app.

## 15. Not proven

- The whole loop with TensorRT in it, overlapped, on a quiet host: all whole-run speeds above.
- Anything on the 3080 Ti, and anything on real interlaced, telecined, MPEG-2, DV or phone files.
- NVDEC against CPU on whole real episodes (one 26 s clip and generated clips so far); how many library files use
  GMC or quarter-pel.
- Why `general` differs by 8 and whether the reference or the engine is off; a passing FP16 `x2plus` engine.
- TensorRT for RealPLKSR and any temporal model; speeds of RealBasicVSR, FlashVSR and SeedVR2 on an A6000.
- Whether `VideoFrame.from_dlpack` into NVENC also works on PyAV 19.1.0 (decode export does not).
- NVENC and NVDEC utilisation during a real run (the sampler does not exist yet); two streams on one card.
- VSR output straight to the final size instead of 2x.
- The lean TensorRT runtime; NVDEC's own deinterlacer; `bwdif` and `fieldmatch` cost against a 150 fps model.
- Rust: no measurement of Python's share exists yet; the verdict rests on the probe, trtvideo's log and the state
  of the crates.

## 16. What building packages 0 to 2 showed

Measured on card 0 (RTX A6000) on the clip of section 2, with `scripts/bench.py`, load 25 to 50.

**The check itself was loose.** cuDNN and TensorRT both shorten "FP32" inputs to 10 bits (TF32) unless told not to.
The reference now runs with `allow_tf32 = False`, and engines are built without `BuilderFlag.TF32`. All numbers in
section 2 were taken against a reference that was itself rounded, some on generated pictures.

**Why TensorRT was wrong.** It was not a fault in the export: TensorRT in strict FP32 matches PyTorch (`general`
139 dB, largest difference 1). It is rounding. The compact and RRDBNet models enlarge an error made in their first
layers until single pixels are off by 5 or more; the same error in the last half of `general` never exceeds 0.4.
PyTorch in FP16 fails the check for the same reason; TensorRT is worse because it also adds up each convolution's
products in FP16. The largest difference of 150 for `x2plus` in section 2 did not come back on real pictures at the
default build level (4 to 6).

| Model | Cure | Route | Fails when |
| --- | --- | --- | --- |
| `span` | none needed | TensorRT FP16 | - |
| `anime` | first 2 stages in FP32 | TensorRT | all in FP16: 5 of 255 |
| `general` | first 28 of 67 stages in FP32 | those in TensorRT, the rest in PyTorch (section 17) | TensorRT alone, 28, 36 or 44 stages: 4 to 6 on generated pictures |
| `x2plus` | first convolution and 3 of 23 blocks in FP32 | PyTorch, `channels_last` | TensorRT with 2, 3 or 4 stages: 4 to 6. PyTorch with 2 stages: 4 on one frame of 787, a fifth faster |
| `x4plus` | none short of FP32 everywhere | PyTorch FP32 | all in FP16: 8 (12 in TensorRT), three times as fast; 16 of 24 stages in FP32: still 7; TF32: 3, a fifth faster |

Speed, 640x480 to 1080p, median of three runs (`x4plus`: one, with other work on the card). "Loop" leaves out
start-up; "before" is the old whole run at a similar load. NVIDIA VSR is measured too, but its numbers stay private.

| Model | Before, whole run | Now, whole run | Loop | Worst picture of 787 |
| --- | --- | --- | --- | --- |
| `lanczos` | 4.7 s, without a container | 14.3 s | 208 fps | - |
| `span` | 31 s | 22 s | 108 fps | 69.5 dB, 2 of 255 |
| `anime` | 50 to 53 s | 24 s | 97 fps | 74.7 dB, 2 |
| `general` | 50 to 53 s | 37 s | 40 fps | 70.7 dB, 3 |
| `x2plus` | 103 s | 107 s | 8.6 fps | 73.2 dB, 2 |
| `x4plus` | - | 853 s | 0.9 fps | the reference itself |

`x2plus` is no faster than before because it is now correct: in FP16 alone it ran at 12 fps and failed the check. The
targets of 12 s for `span` and 15 s for `anime` and `general` are missed, by the container's start and start-up.

- **Order matters when lowering precision.** `module.half()` followed by `.float()` on the first layers leaves them
  with rounded weights, and the cure seems not to work. Lower only the rest.
- **Casting every convolution's inputs to FP32** while keeping FP16 between them (the survey's proposal) passed for
  `x2plus`, but TensorRT then finds no fast kernel: slower than PyTorch.
- **NVENC wants one block of memory.** With Y and UV in two allocations pictures were torn (19 to 24 dB) without an
  error. Row 8 of section 2 said "works" because it did not compare pictures. Rows are on steps of 256 bytes, and a
  picture is kept until its packet is out.
- **Python's lock** cost the fast engines half their speed: three threads each waited up to 5 ms for it.
  `sys.setswitchinterval(0.0005)` took SPAN from 74 to 107 fps in the loop.
- **Start of the container** takes 6 to 8 s on the development machine, whose Docker data is on network storage. That
  is the main part of a short clip's time from the command line. The web worker runs the runner in its own container
  and does not pay it.
- **Pick on whole clips.** A setting that passed on 42 pictures of `x2plus` failed on frame 767. `bench.py` compares
  every frame.
- Not measured: the 3080 Ti, and any clip other than this one. The check on the first 8 pictures of every run guards
  against a clip that behaves differently, but not after those 8.

## 17. What building package 3 showed, and `general`

Measured on card 0 (RTX A6000) on 27 December.

### `general`: why TensorRT failed, and what runs now

TensorRT's half-precision convolutions add up their products in half precision too (its engine lists the kernel
`f16f16_f16f16_f16`); PyTorch's do not. Eight of the later convolutions alone: largest error 0.081 in TensorRT, 0.022 in
PyTorch. The errors of the stages add up, and hard edges between strong colours show them most: with 28, 36 and 44 of 67
stages in FP32 the generated clips stayed at 4 to 6 of 255. Any 10 stages in FP16, wherever they are, cost up to 2.5.

- The cast pattern of the survey gives right pictures (at most 2), but TensorRT 11.5 then takes the plain FP32 kernels:
  slower than FP32 everywhere. Allowing TF32 for the later stages is right too, and no faster.
- TensorRT is good at what PyTorch is bad at: eight convolutions in FP32 take 8.1 ms against 14.1 ms, in FP16 3.4 against
  4.3 ms. So **TensorRT runs the first 28 stages in FP32 and PyTorch the other 39 in FP16**.

| `general`, 640x480 | Model stage alone | Clip of 787 | Generated clip of `gpu_smoke.sh` |
| --- | --- | --- | --- |
| PyTorch, 24 stages in FP32 (before) | 30 fps | 3 of 255 | 2 |
| TensorRT, 28 stages in FP32 (refused) | 44 fps | 3 | 4 |
| both, 28 stages in FP32 (now) | 39 fps | 78.8 dB, 1 | 73.2 dB, 2 |

It has a name and a record of its own, so the refused engine stays refused and the limits are as they were. The same
split also helps `x2plus` (section 18).

### Decoding on the card: built, and off unless asked for

It works as planned, with the CPU as fallback, but it buys nothing and has a fault of its own, so the CPU decodes by
default and `OPENUPSCALE_DECODE=card` turns NVDEC on.

**No speed.** SD video takes the CPU 0.2 to 0.7 s for 787 pictures, in a thread that waits for the model anyway. A whole
episode (45,625 pictures, 640x480 H.264, `span` to 1080p, quiet machine) took 398 s with the CPU decoding and 399 s with
the card. The same on a short H.264 clip, median of three, load 10 to 45:

| Engine | Before | Now, CPU decodes | Now, card decodes | CPU cores, CPU and card |
| --- | --- | --- | --- | --- |
| `lanczos` | 13.7 s, loop 197 fps | 10.8 s, 210 | 15.3 s, 197 | 2.4, 1.8 |
| `span` | 21.4 s, 99 | 18.0 s, 121 | 19.4 s, 116 | 1.7, 1.4 |
| `anime` | 22.2 s, 78 | 18.3 s, 98 | 19.6 s, 94 | 1.6, 1.5 |
| `general` | 39.9 s, 29 | 31.8 s, 37 | 32.5 s, 37 | 1.5, 1.4 |

Only `general` owes its gain from "before" to the code; for the others it is mostly the load of the machine. The card
costs a second at the start, for comparing, and saves up to half a CPU core.

**Three ways to be wrong without an error**, found by comparing every picture of 31 whole episodes with the CPU's:

| Fault | Found in | Seen beforehand? |
| --- | --- | --- |
| Global motion (section 2) | none of the 31 | yes, from the packets |
| MPEG-4 drifts: each picture is built on the one before and the card rounds differently, so the difference grows until a picture that stands alone. XviD goes up to 300 without one | 4 of 22 MPEG-4 files under 45 dB, down to 40.6; within the first 100 pictures of a group never under 47 (11 files looked at by position) | yes: with more than 100 in a group the CPU decodes. That was every MPEG-4 file here |
| Damaged data: the CPU hides it, the card shows rubbish and says nothing | 1 of 4 MPEG-1/2 files, 58 pictures down to 21 dB; also an H.264 clip damaged on purpose, 34 dB | **no**. FFmpeg does not pass on the decoder's status |

Undamaged H.264 and HEVC were identical on every picture of five whole episodes. The first two groups of a file are
compared before it starts, H.264 and HEVC for equality, but that says nothing about later damage.

**What saves time is the rest of the package.** Motion repair now happens in the reader. For an interlaced clip (900
pictures to 1,800, `lanczos`) the lossless file and its pass are gone: 20.3 s instead of 27.1, with 1.8 cores instead of
4.1; with `span`, where the model is the limit, 36.9 s and 37.5. The pictures are identical to the old way's
(`framemd5`, three kinds of repair, two codecs). Nothing is copied: the container sees the one file, read-only.

- A lossless file is still made for a sample (its sound must be cut with it), for joined recordings whose clocks
  begin again, and for mirrored or oddly turned video.
- **Memory from another stream.** A picture copied out of the decoder on one CUDA stream and read on another needs
  `record_stream`, or PyTorch gives its memory to the next picture too early.
- AVCHD camcorders store a picture as two packets, one for each field. The check for lost pictures counted packets, and
  knows this now.
- If the card fails in the middle of a file, the whole file is done again with the CPU decoding, so no file is half one
  decoder's.
- Not measured: the 3080 Ti, a host under full load, and 4K sources. There the card may be worth its risk.

## 18. Start-up, `x2plus` and `x4plus`

Measured on card 0 (RTX A6000) on 27 December, 640x480. The picture limits are as they were.

### `x2plus` and `x4plus` with TensorRT

Model alone, against PyTorch in strict FP32, on 16 pictures of the clip and 4 generated ones (`x4plus`: 6 in all):

| Model | Engine | Per picture | Worst | |
| --- | --- | --- | --- | --- |
| `x2plus` | PyTorch, 4 stages in FP32 (before) | 113 ms | 73.3 dB, 2 | |
| | TensorRT, all in FP16 (as trtvideo builds it) | 66 ms | 58.7 dB, 12 | refused |
| | TensorRT, 4 or 8 stages in FP32 | 73, 89 ms | 62 dB, 6 and 5 | refused |
| | TensorRT for 4 stages in FP32, PyTorch, TensorRT for the last 7 blocks | 84 ms | 63.2 dB, 5 | refused |
| | **TensorRT for 4 stages in FP32, PyTorch for the rest in FP16** | 91 ms | 73.3 dB, 2 | runs now |
| | TensorRT, all in FP32 (the TF32 flag changes nothing) | 143 ms | 130.7 dB, 1 | right, slower |
| `x4plus` | PyTorch FP32 (before) | 952 ms | the reference | |
| | **TensorRT, all in FP32** | 600 ms | 127.3 dB, 1 | runs now |

- trtvideo has no secret: it exports in FP32, converts with `onnxconverter_common.float16` and builds with the defaults.
  Its engine is off for the reason in section 17, half-precision sums. PyTorch's FP16 blocks are nearly as fast as
  TensorRT's, so what is left of its lead is 91 against 66 ms.
- Every picture of whole runs: `x2plus` 787 pictures, 73.3 dB, 2 of 255; `x4plus` 200 pictures, 133.1 dB, 1.
- The folding of four pixels into one stays in PyTorch, so the engine takes any size, and the export cannot scramble it.
- **Memory.** While its engine is checked, `x4plus` takes 12.9 GB of the card (7.6 before), since the model in PyTorch is
  there too. Where that does not fit, the engine gives way for the run and PyTorch does it as before. `x2plus`: 2.5 GB.
- **Fixed: odd sizes.** Before an engine, pictures of odd size got a copied row or column. That changed the pixels at the
  edge by up to 131 of 255, so the check refused the engine, for every later video too. An engine refused for this
  stays refused until its record is deleted.
- **`anime` is close to its limit.** Off by up to 7 on generated patterns with hard edges, at every size and not only at odd
  ones, and by up to 3, which is allowed, on six clips of drawn film (829 pictures in all). One such pattern switches the
  engine off for good on that card. Then the split of `general` takes over, no longer PyTorch alone:

  | `anime`, 640x480, shared card | Model alone | Patterns | Drawn film |
  | --- | --- | --- | --- |
  | TensorRT, 2 stages in FP32 (first choice) | 7.6 ms | 7 | 3 |
  | TensorRT, 20 of 35 stages in FP32 | 14.4 ms | 3 | 2 |
  | **both, 2 stages in FP32 (second choice)** | 10.6 ms | 2 | 1 |
  | PyTorch, 2 stages in FP32 | 11.3 ms | 2 | 1 |

  The limits of the check are as they were.

### Start-up

One `span` run of 60 pictures inside a running container: **8.5 s before, 5.2 s now**.

| Part | Before | Now |
| --- | --- | --- |
| Start of a container, any image, on this machine | about 3.3 s | the same; the web worker does not pay it |
| Import of PyTorch | 2.1 s | the same |
| Import of Spandrel | 2.3 s | 0.1 s: two of its architectures, which we do not use, drew in torchvision and PyTorch's compiler |
| CV-CUDA, model, engine | 0.5 s | the same |
| Check of 8 pictures | 1.1 s for `span`, 3.8 s for `x2plus` | the same |
| End of Python | about 1 s | 0.5 s (`gc.freeze`) |

Finding out how motion was stored takes 0.3 to 5.0 s instead of 0.7 to 16.4 s (six episodes, the same answers): the
five parts of a file are read side by side.

**No warm runner yet.** It would save the web app about 4 s for each further clip of a round. But the runner is a
child of `openupscale.sh`, which is stopped as one process group; a process that outlives a job would hold memory on a
shared card, and NVIDIA VSR takes one picture size per process. It belongs with one process per engine and round
(package 4), when rounds are changed anyway.

Whole runs of 200 pictures at the model's own size, `docker run` to its end, one run each, idle card, load 15 to 25:

| Model | Before | Now |
| --- | --- | --- |
| `span` | 11.6 s | 8.3 s |
| `anime` | 13.0 s | 10.7 s |
| `x2plus` | 39.0 s | 30.0 s |
| `x4plus`, 60 pictures | 97.4 s | 70.9 s |
