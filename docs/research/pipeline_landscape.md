# How the fastest open video upscalers are built

Written 2026-12-26. Feeds [the GPU pipeline plan](../design/gpu_pipeline_plan.md) ("the plan"); the changes it should
take are in section 9. The weight is on the heavy models: RealESRGAN x2plus and x4plus (RRDBNet) must run fast **and**
correctly, not be swapped for lighter ones.

**Standing of each statement.** File paths are in the named project at the commit in section 10; that source was read.
"Published" is the project's own number, not repeated by us. "Simulated" is a small NumPy run on two CPU threads made
for this survey (section 2). "Estimate" is arithmetic. "Unverified" is said where it applies. No GPU was used.

## 1. Summary

1. **Our design is the right one.** The fast projects (trtvideo, libaji, jasna, NisshokuSR, vidpipe) all keep frames
   on the card from NVDEC to NVENC and overlap the stages. Only libaji's own CUDA kernels go further.
2. **The wrong x2plus engine is probably not an overflow.** The largest activation we saw is about 90; FP16 holds
   65,504. The better explanation is how the products are *added up*: TensorRT may keep the running sum of a
   convolution in FP16. NVIDIA documents how to ask for FP32 sums while keeping FP16 inputs (section 2).
3. **On the A6000 that should cost little.** Its peak rate is the same with FP32 sums as with FP16 sums (154.8 TFLOPS).
   GeForce cards, so our 3080 Ti, run it at half rate.
4. **Nobody we read has shown a correct FP16 TensorRT x2plus.** They compare one FP16 TensorRT engine with another,
   or not at all. A checked engine would put us ahead.
5. For a heavy model the pipeline is no longer the limit: trtvideo, vs-mlrt and TheAnimeScripter land within 2% of
   each other. What is left is the model itself: a correct engine, not repeating work on held frames, more cards.

## 2. RRDBNet (x2plus, x4plus) on TensorRT without a wrong picture

### What our own probe did and did not prove

From `results/speed/probes/trt_probe.py` and its logs (33.7 dB, largest difference 150 for FP16; 58.6 dB, 8 for FP32):

- The FP16 engine was built at optimisation level 1 and the FP32 engine at level 0. Two things changed, not one.
- The x2plus log has no "torch fp16 against torch fp32" line. The reference itself was never checked.
- "FP32" was not FP32 on either side. PyTorch's convolutions and TensorRT both use TF32 (10-bit mantissa, FP32 sums)
  by default on Ampere ([PyTorch](https://docs.pytorch.org/docs/2.16/notes/cuda.html),
  [TensorRT](https://docs.nvidia.com/deeplearning/tensorrt/latest/inference-library/accuracy-considerations.html)).
  That may explain why two "FP32" runs differ by 8.
- The input was one synthetic picture (enlarged noise). Real frames may be kinder.

### Simulated: where the accuracy goes

Our weights, 64x64 input (x2plus) and 32x32 (x4plus), against FP32. "FP16 sums" adds 16 products exactly, then rounds
the running sum to FP16. This imitates one kind of tensor-core kernel; it is **not** TensorRT.

| Variant | x2plus, smooth noise | x2plus, gradient | x4plus, smooth noise | x4plus, gradient |
| --- | --- | --- | --- | --- |
| Largest activation | 83 | 90 | 26 | 25 |
| FP16 values, FP32 sums | 53.3 dB, max 15.2 | 52.2 dB, max 5.7 | 55.5 dB, max 5.4 | 59.2 dB, max 2.4 |
| FP16 values, FP16 sums | **44.0 dB, max 24.0** | **45.5 dB, max 11.1** | 52.0 dB, max 7.3 | 53.0 dB, max 4.3 |
| same, all layers after the body in FP32 | 44.1 dB, 23.6 | 45.6 dB, 11.1 | 52.2 dB, 7.2 | 53.2 dB, 4.5 |
| same, residual additions in FP32 | 43.6 dB, 30.3 | 45.3 dB, 9.0 | 52.4 dB, 7.5 | 56.6 dB, 3.9 |
| same, tail, residuals and every `conv5` in FP32 | 49.5 dB, 10.8 | 49.4 dB, 6.8 | 54.0 dB, 6.2 | 54.9 dB, 4.3 |
| TF32-like everywhere | 54.1 dB, 13.2 | 52.8 dB, 4.3 | 55.9 dB, 4.7 | 62.5 dB, 1.4 |

What follows:

- Overflow is ruled out for these inputs. Tools that only look for large values will find nothing: ModelOpt AutoCast
  keeps a node in FP32 above `data_max` 512 ([guide](https://nvidia.github.io/Model-Optimizer/guides/8_autocast.html)),
  and onnxconverter-common only clamps constants.
- Keeping the last layers or the residual additions in FP32 does **not** help x2plus (residuals help x4plus a little).
  The loss is spread over the 345 convolutions of the dense blocks, a large part of it in `conv5` (192 inputs).
- FP16 sums explain about 9 dB, not everything: the real engine was at 33.7 dB. Build level, fusion and the unchecked
  reference are still open.
- **Check B ("largest difference at most 3") is stricter than any FP16 or TF32 route reached** on smooth noise or the
  x2plus gradient. PyTorch FP16, which we ship today, would probably fail it as well.

Two outside findings agree:

- libaji (`experimental/native-more/README.md`) profiled ESRGAN on TensorRT: every convolution ran on
  `..._f16f16_f16f16_f16` kernels, FP16 sums. Its ESRGAN models are "far from fp32 on both (2x ~36 dB, 4x ~27 dB),
  because its activations grow past what fp16 accumulation holds"; FP32 sums gain "about +9 dB" there.
- vidpipe (`docs/perf-log.md`, section 4) on a 34-convolution SRVGG, the architecture of `general`: PyTorch FP16 is
  63.8 dB from FP32, TensorRT FP16 **53.5 dB**. This is the likely reason `general` narrowly fails our check too.

### The documented fix

[TensorRT, Precision Control](https://docs.nvidia.com/deeplearning/tensorrt/latest/inference-library/precision-control.html):
the sum's type is "the input type or a wider type, at the whim of the optimizer". To force FP32 sums, cast the operands
to FP32 before the convolution and cast the result back; the builder "normally fuses this cast pattern" and still
considers kernels with FP16 inputs. It names this "the supported way" for convolutions in strongly typed networks.
In ONNX, for each `Conv`: `Cast(x, FLOAT)`, `Cast(weight, FLOAT)`, `Conv`, `Cast(y, FLOAT16)`.

| Card | FP16 inputs, FP16 sums | FP16 inputs, FP32 sums | TF32 |
| --- | --- | --- | --- |
| RTX A6000 | 154.8 TFLOPS | **154.8** | 77.4 |
| RTX 3080 (nearest listed to our 3080 Ti) | 119 | 59.5 | 29.8 |

Peak, dense, from the [GA102 whitepaper](https://images.nvidia.com/aem-dam/en-zz/Solutions/geforce/ampere/pdf/NVIDIA-ampere-GA102-GPU-Architecture-Whitepaper-V1.pdf),
tables 2 and 3. **Unverified:** that TensorRT 11.5 has a fast kernel of this kind on sm_86 and fuses the pattern from
ONNX. BF16 also sums in FP32 but keeps fewer digits than FP16, so it is not a fix.

**Tried on 27 December:** the pattern gives right pictures but is not fused. TensorRT 11.5 takes its plain FP32 kernels on the
A6000, which is slower than FP32 without casts ([plan, section 17](../design/gpu_pipeline_plan.md)).

### Order of experiments (each a few minutes on one A6000)

1. References: PyTorch FP32 with `torch.backends.cudnn.allow_tf32 = False`, then TF32 and FP16 against it, on 8 real
   frames and the synthetic one. This shows what today's route is worth.
2. The plain FP16 engine at levels 0, 1, 3 and 5. If quality jumps with the level, it is a kernel or fusion choice.
3. The cast pattern around every `Conv`. Read the engine's layer list for the kernel names, and time it.
4. Cast only `conv5` and `conv4` of each dense block, for the 3080 Ti, where FP32 sums are half rate.
5. If all fail: [Polygraphy](https://github.com/NVIDIA/TensorRT/tree/main/tools/Polygraphy) `debug precision` to search
   for the layers; last, a TF32 engine (built at the normal level this time, not level 0).

### Export traps

- **`pixel_unshuffle` (x2plus only).** PyTorch's newer exporter turned it into ONNX `SpaceToDepth`, whose channel order
  differs: colours mix and fade. trtvideo shipped that fault, then fixed it (`docs/CHANGES.md`;
  `src/trtvideo/cli/export_onnx.py` writes reshape, transpose, reshape and refuses a graph with `SpaceToDepth`). Our
  older exporter passed in FP32, so this is not our fault today, but that exporter is deprecated and the trap waits.
- **Padding becomes a constant.** Our x2plus log warns that `if pad_h or pad_w` was fixed at export. A dynamic engine is
  then wrong or fails for odd sizes. Pad to a multiple of 2 outside the model and crop after it.
- **Stream.** The same logs warn that running TensorRT on the default CUDA stream forces extra waits. Use an own stream.

### How the others handle FP16 for ESRGAN

| Project | Method | Proof of the picture |
| --- | --- | --- |
| trtvideo | FP32 export, then `onnxconverter_common.float16`, FP32 in and out | FP32 ONNX on CPU against PyTorch, 80 dB. The FP16 engine is compared only with other tools' FP16 engines (at least 42 dB) and encoded output (at least 35 dB) |
| vs-mlrt | same converter, ModelOpt `convert_to_f16` as fallback (`scripts/vsmlrt.py`, `convert_model`). FP32 layer lists exist for RIFE and SAFA only, not ESRGAN | none |
| TheAnimeScripter, enhancr, VSGAN | ready-made FP16 or FP32 ONNX | by eye ("verified output" column) |
| REAL-Video-Enhancer | Torch-TensorRT, one precision; its comment says mixed engines "seem to not like" the export | none |
| Vela | TensorRT 10 weak typing, FP16 flag | not checked further |
| ComfyUI-Upscaler-Tensorrt | FP16 engines | none |
| RealESRGAN-TensorRT-Upscaler | `torch2trt`, `fp16_mode=True` | prints the largest error, no limit |

So the plan's hope that trtvideo "publishes passing x2plus runs" (section 9 there) is weaker than it reads: those runs
prove that three FP16 engines agree with each other, not that they agree with the model.

**Tiling** is not a precision fix. It saves memory; a 640x480 frame needs none (337 MiB engine). video2x cuts frames
into 200-pixel tiles with 10 pixels of overlap, which costs repeated work and risks seams. libaji uses 128 pixels of
overlap and blends only the middle 16. Do not tile SD sources.

## 3. Best published speeds per model

End to end = decode, model and encode. "At 480p" scales by pixel count to 640x480 (estimate, favours nobody).

| Model | Card | Published | At 480p | Kind, source |
| --- | --- | --- | --- | --- |
| **x2plus** | RTX 3090 | 6.33 fps at 720p (vs-mlrt), 6.22 (trtvideo) | about 19 | end to end, trtvideo README |
| x2plus | RTX 4090 | 10.44 at 720p (trtvideo), 10.40 (TheAnimeScripter) | about 31 | end to end, same |
| ESRGAN 2x (same size of network) | RTX 5090, 402 W | 64.1 fps at 640x480 | 64 | model only, libaji's own kernels, `BENCHMARKS.md` |
| **ESRGAN 4x** (x4plus size) | RTX 5090, 402 W | 16.4 fps at 640x480 | 16 | same |
| ESRGAN 4x | RTX 4090 / 3060 | 6.7 / 2.2 fps at 512x512 | 5.7 / 1.9 | images in ComfyUI |
| SPAN | RTX 3090 / 4090 | 55.8 / 100.1 fps at 720p | 167 / 300 | end to end, trtvideo |
| Compact 2x (`anime` family) | RTX 4090 | 139.7 fps at 720p | 419 | decode and model, VSGAN |
| animevideov3 | RTX 3090 Ti / 4090 | 18.7 / 38.7 fps at 1080p, shown at 2x | 126 / 261 | enhancr, 2024 or older |
| SRVGG 4x (`general` size) | RTX 3050 Ti laptop | 11.3 fps at 960x540, from 0.84 | 19 | end to end, vidpipe |

Ours: x2plus 9.2 fps today, 11.1 with `channels_last`, 14.8 with the (wrong) TensorRT engine, on a loaded host. An A6000
is close to a 3090, so **about 18 fps for x2plus and 4 to 5 for x4plus at 640x480** is the honest target for one card
(estimate). A 22-minute episode is then about 37 minutes, or roughly 2.3 hours for x4plus.

Beyond TensorRT, libaji's own CUDA kernels are 1.43x TensorRT for ESRGAN 2x and 1.27x for 4x on an RTX A5000, partly by
avoiding the copies TensorRT makes at each concatenation. libaji has **no licence file**: copy no code from it.

## 4. Why plain Real-ESRGAN and video2x are slow

**Real-ESRGAN** (`inference_realesrgan_video.py`, `realesrgan/utils.py`): one loop reads a pipe, runs the model, writes a
pipe and waits for the card, so nothing overlaps. `enhance` converts and transposes on the CPU, and downloads the large
picture **as FP32**, four times the bytes of 8-bit, to scale it on the CPU; libx264 then encodes it. vidpipe measured this
pattern: of about 1,090 ms a frame, 694 ms were the conversion back to NV12 and 320 ms the model. A user's patch that
moved scaling and rounding to the card reports 0.8 to 4.6 fps ([650](https://github.com/xinntao/Real-ESRGAN/issues/650)).
The project's own answer is several processes per card, each with a part of the file cut by time. It also **drops a
frame** and carries on after a `RuntimeError`, such as out of memory.

**video2x** (`src/libvideo2x.cpp`, `conversions.cpp`, `filter_realesrgan.cpp`): one thread does everything, one frame at
a time. Each frame builds two swscale contexts, is copied row by row twice and goes to Vulkan and back. ncnn runs
200-pixel tiles, so a 640x480 frame is twelve runs. swscale is not told the source matrix, while the output keeps the
source's tag. This matches our measurement: 97 to 99% of the runner's time for fast models was CPU encoding and colour.

## 5. The projects

| Project | Frames | Queues and threads | Many cards | Resume | Colour | Licence, state |
| --- | --- | --- | --- | --- | --- | --- |
| [trtvideo](https://github.com/egor-fedorov/trtvideo) | NVDEC to NVENC on the card (PyNvVideoCodec) | `ThreadedDecoder`, then one GPU stream | no | no | fused CUDA kernel for limited BT.709, else CV-CUDA; PTS kept | Apache-2.0, active |
| [libaji](https://github.com/the-database/animejanai-inference) (`aji_encode`), used by [VideoJaNai](https://github.com/the-database/VideoJaNai) | on the card | ring of 3 frames in flight: +6 to +34% on a 5090 | choose one | none seen | several matrices; 4:4:4, 10-bit | **no licence** / GPL-3.0, very active |
| [jasna](https://github.com/Kruk2/jasna) (video restoration, not an upscaler first) | on the card; VALI or PyAV decode, **PyAV NVENC** | 4 threads, queues bounded by frames | choose one | fingerprinted checkpoints | own kernels, tags copied | AGPL-3.0, very active |
| [TheAnimeScripter](https://github.com/NevermindNilas/TheAnimeScripter) | on the card (own `nelux` library) | read, process, write; 32 slots, fewer above 1080p | not seen | not seen | range and matrix handled | AGPL-3.0, very active |
| [vidpipe](https://github.com/venki-byte/vidpipe) | on the card | bounded queues; overlap gave only 4% on a heavy model | no | chunks | fused kernel | MIT, new, small |
| [NisshokuSR](https://github.com/krnzhnr/NisshokuSR) | on the card, C++ | not read in depth | not read | not read | fused kernel | MIT, Windows |
| [Vela](https://github.com/mengkzhaoyun/vela) | NVDEC through FFmpeg, then pinned host memory | per card worker | **keyframe segments, idle cards take the next** | finished segments kept | resize and sharpen on the card | MIT, new |
| [vs-mlrt](https://github.com/AmusementClub/vs-mlrt) (`vstrt`) | CPU frames, copied both ways per stream | `num_streams` contexts, VapourSynth asks for frames in parallel | by `device_id` | no | user's script (zimg) | GPL-3.0, active |
| [VSGAN-tensorrt-docker](https://github.com/styler00dollar/VSGAN-tensorrt-docker) | vs-mlrt, `vspipe` piped to ffmpeg | 2 to 10 streams | every n-th frame to card n, interleaved | no | scripts assume 709 | BSD-3-Clause, active |
| [enhancr](https://github.com/mafiosnik777/enhancr) | same | streams | no | no | assumes 709 | GPL-3.0, last push January 2024 |
| [REAL-Video-Enhancer](https://github.com/TNTwise/REAL-Video-Enhancer) | ffmpeg pipes, RGB on the CPU | 3 threads, 25 slots | no | no | RGB pipes | AGPL-3.0, active |
| [chaiNNer](https://github.com/chaiNNer-org/chaiNNer) | ffmpeg pipe, NumPy per node | graph of nodes | no | no | RGB pipe | GPL-3.0, active |
| [video2x](https://github.com/k4yt3x/video2x) | section 4 | one thread | no | no | section 4 | AGPL-3.0, last commit March 2026 |
| [Real-ESRGAN](https://github.com/xinntao/Real-ESRGAN) | section 4 | one loop | parts by time | no | OpenCV, BGR | BSD-3-Clause, last push August 2024 |
| [Flowframes](https://github.com/n00mkrad/flowframes) | picture files on disk, encoded in chunks while the model runs | separate programs | no | from finished chunks | through files | GPL-3.0, interpolation only |
| Waifu2x-Extension-GUI | picture files on disk, separate programs, segments | separate programs | per program | segments | through files | **personal use only: copy nothing** |

"No" means not found in the files read. NVIDIA's own material adds little we do not use:

- [PyNvVideoCodec](https://pypi.org/project/PyNvVideoCodec/) 3.0.0 (MIT) is good for H.264 and HEVC in MP4; the plan
  already rejects it for AVI (row 6). [VideoProcessingFramework](https://github.com/NVIDIA/VideoProcessingFramework)
  (Apache-2.0) is archived in its favour.
- [Maxine VFX samples](https://github.com/NVIDIA-Maxine/Maxine-VFX-SDK) are MIT, the runtime is not; we use the wheel.
- [DeepStream libraries](https://github.com/NVIDIA-AI-IOT/deepstream_libraries) bundle CV-CUDA and PyNvVideoCodec, both
  considered. Full DeepStream is built for many live streams (general knowledge, samples not read).
- FFmpeg `vf_tensorrt` with [nv-tensorrt-wrapper](https://github.com/DutchPiPi/nv-tensorrt-wrapper) is a 2021 patch with
  no licence file. No maintained TensorRT filter was found.
- Rust: [neo](https://github.com/infinition/neo) goes NVDEC to NVENC on the card, but infers through ONNX Runtime or
  tract. It does not change the plan's verdict.

## 6. Traps the others already hit

- **NVENC still owns the picture after `encode()` returns.** jasna gives it a new tensor each time and keeps it alive
  (`jasna/media/video_encoder.py`, `_packed_frame`). A ring that reuses the slot too soon gives torn frames.
- jasna uses the same PyAV route as our WP1: `VideoFrame.from_dlpack`, `primary_ctx=0`, `current_ctx=1`. It adds two
  rules: DLPack **refuses the default CUDA stream**, and rows must start on 16-byte steps.
- Its measurements support our decode choice: PyAV with NVDEC is within 1% of the faster VALI library up to 1080p.
- A stage with its own CUDA stream must wait for the stream that made its input
  (`TheAnimeScripter/src/infra/cudaStreams.py`); otherwise it reads half-written frames.
- video2x has open reports of broken timestamps on AVI input (1521) and lost frames (1318), titles only read. These
  are exactly the checks we already plan.
- jasna's INT8, FP8 and vidpipe's INT8 trials were slower, less accurate, or both. Do not spend time there.

## 7. Two ways to make heavy models faster without changing them

**Reuse held frames.** Many sources repeat pictures. libaji compares each source frame with the last upscaled one and
reuses that result. Published: 16% of frames on a 1999 DVD, 30 to 57% on web episodes, and 24 to 31% less wall time
where the model is the limit; a reused frame is at least 48.8 dB from a fresh one. For x2plus this may be worth more
than any engine tuning. Start with the safe form: reuse only when the decoded planes are **identical**, which cannot
change the picture. How often that happens in our library is unknown; a CPU count over some files answers it.

**One file on several cards.** Vela cuts at keyframes and lets each free card take the next piece; it reports eight
cards at about 143 fps together, about 20 each, with RealPLKSR. Per-frame models lose nothing at the cuts. It also
gives resume for free: finished pieces are kept. For x4plus at 2.3 hours an episode, both matter.

## 8. Adopt, have, avoid

MIT, BSD and Apache-2.0 code may be included in our AGPL-3.0 repository with its notices; GPL-3.0 and AGPL-3.0 code may
be combined with it. Record any lifted code beside the file.

| Adopt | From | Licence |
| --- | --- | --- |
| FP32 sums by casts around `Conv` | NVIDIA documentation | method only |
| Export with explicit `pixel_unshuffle`; refuse `SpaceToDepth`; small ONNX-on-CPU check | trtvideo | Apache-2.0 |
| NVENC lifetime, stream and pitch rules | jasna | AGPL-3.0 |
| Keyframe pieces, idle card takes the next, resume | idea from Vela | MIT |
| Held frames, identical first | idea; write our own (enhancr has an SSIM form) | libaji code **not** usable |
| Fused CUDA colour kernel, only if colour shows up in the profile | vidpipe or trtvideo | MIT, Apache-2.0 |
| BasicVSR++ split into six TensorRT engines (loop body, flow, upsample), as a pattern for RealBasicVSR | jasna | AGPL-3.0 |

**We already have or plan:** frames on the card, bounded overlapped stages, one encode, engine cache with card and
version in the key, file lock, timestamps kept, batch 1, fallback with a reason, picture check before use. The last one
is stricter than anything found.

**Avoid:** code from libaji, ComfyUI-Upscaler-Tensorrt (CC BY-NC-SA 4.0) and Waifu2x-Extension-GUI; VapourSynth as a base
(CPU frames, second runtime); more processes per card for heavy models; INT8; tiling SD; cutting by time instead of
keyframes; continuing after a failed frame; ready-made engines.

## 9. Changes proposed to the GPU pipeline plan

Ranked. The plan itself was not edited.

1. **Section 9, "Mixed precision for RRDBNet", and WP2:** replace "keep the layers that overflow in FP32" by the cast
   pattern around every `Conv`, then the order of experiments in section 2. Expected outcome per card type: all
   convolutions on the A6000; on the 3080 Ti a measured choice, or PyTorch. Try the same on `general`.
2. **Section 10, check B:** fix the reference first. It must be PyTorch FP32 with TF32 off, on real frames as well as
   synthetic ones; log PyTorch FP16 against the same reference. If PyTorch FP16 fails "at most 3" on real frames, the
   rule rejects what we ship today, and the **owner** should decide. Suggested: at least 50 dB, and no further from
   true FP32 than PyTorch FP16 is on the same frames. Do not change the limit before that measurement.
3. **Section 5, `x2plus` and `x4plus`:** target about 18 and 4 to 5 fps on one A6000 (estimate) instead of "13 to 15",
   built at the default level or higher. Drop the claim that trtvideo's x2plus runs "pass" (section 2 above).
4. **WP2 export:** pad outside the model; refuse a graph with `SpaceToDepth`; compare a small ONNX with PyTorch on the
   CPU in the test suite (needs `onnxruntime` in the test tools only); test an odd frame size.
5. **WP1, now being built:** never reuse a picture handed to NVENC until its packet is out, or give a new tensor each
   time; run conversion on an own CUDA stream, never the default one; 16-byte rows. Add a test that compares **every**
   frame of a clip in which each frame is different.
6. **WP2 runtime:** run TensorRT on an own stream with explicit waits between stages. Try CUDA graphs (bit-exact and 2
   to 10% less wall time in jasna); they suit static engines, so compare with the dynamic one.
7. **New small package after WP3, held frames:** count identical decoded frames in the library first (CPU only). Build
   it if the share is worth it, off in blind rounds and benchmarks, with the reuse count in the report.
8. **WP9 to WP5, one file over several cards:** move it up for `x2plus` and `x4plus`, as keyframe pieces with resume.
   Test: joined output has the same frames and timestamps as one run. Keep whole files per card for fast models.
9. **WP6 benchmark:** use trtvideo and vs-mlrt as outside x2plus baselines, and report **distance from true FP32 next
   to speed**. No project found publishes that for x2plus.
10. **WP8:** name jasna's split of BasicVSR++ as the pattern for RealBasicVSR on TensorRT. This makes that row
    "proven for a close relative" instead of "unproven".
11. **Section 8, Rust:** no change. Own CUDA kernels for RRDBNet (1.3 to 1.4x on Ampere in libaji) are the only larger
    step left after a correct engine; consider them only after items 1, 7 and 8.

## 10. Sources and limits

Source read at: trtvideo `29cfd39`, animejanai-inference `916b741`, VideoJaNai `8326db5`, jasna `187a28a`,
TheAnimeScripter `8d0ad07`, vs-mlrt `06cee6f`, VSGAN-tensorrt-docker `6d771fd`, REAL-Video-Enhancer `2f7a12d`, chaiNNer
`f223edb`, enhancr `6d1859a`, video2x `7db9c18`, Real-ESRGAN `a4abfb2`, Flowframes `3fe2ecb`, Waifu2x-Extension-GUI
`13d3ad3`, VideoProcessingFramework `529fb19`, Maxine-VFX-SDK `f12bd18`, vidpipe `d7d317f`, NisshokuSR `52c0045`, Vela
`674a2b5`, neo `b150dfc`, ComfyUI-Upscaler-Tensorrt `f428364`, Spandrel `e1f2ea1`.

- Read: the parts that move frames, build engines and set precision. NisshokuSR, neo, Flowframes, Waifu2x-Extension-GUI,
  VideoProcessingFramework and Maxine were only skimmed.
- Published speeds come from different cards, clips and encoders; only trtvideo compares tools under one method.
- The simulation covers tiny synthetic inputs and one model of FP16 sums. The A6000 experiments of section 2 decide.
