# Restoring recorded television

OpenProcessor research and implementation plan  
24 December 2026  
Ubuntu 24.04 · NVIDIA Ampere · Local batch processing

**Start with one episode from each transfer type. Recover the original motion, then decide how much enhancement the picture can tolerate.**

On the Z840, start with one job per visible RTX A6000 or 3080 Ti. Send clean progressive or film-derived material to a small 2× model. Give damaged tape its own field correction and cleanup pass. Keep the recording as the master and publish a separate SDR viewing copy.

| Recording | First comparison | Choose by |
|---|---|---|
| DVD or digital TV | Correct cadence, then compare Lanczos against LiveActionV1 SPAN in trtvideo. [[22]](https://github.com/egor-fedorov/trtvideo) [[25]](https://github.com/jcj83429/upscaling/blob/main/2xLiveActionV1_SPAN/README.md) | Facial texture, scrolling text and cost per finished hour. |
| Digitized VHS | Compare BWDIF with QTGMC at the same field rate. Add mild cleanup only where it helps. [[3]](https://ffmpeg.org/ffmpeg-filters.html) [[5]](https://wiki.selur.net/index.php?title=Vapoursynth_QTGMC) | Motion, color bleed, jitter and retention of fine detail. |
| A favorite episode | Compare a temporal restoration model and a Topaz sample against the winning simple pass. [[31]](https://github.com/ckkelvinchan/RealBasicVSR) [[58]](https://docs.topazlabs.com/topaz-video/filters/enhancement) | Blind preference in motion. Reject changes to identity or lettering. |

### What to build first

Wrap existing workers in a small Rust service. Use FFmpeg for inspection, cadence correction and muxing, and benchmark trtvideo as the GPU baseline. It already keeps eligible frames on the GPU and fuses some color conversions. The best reasons to write custom code are correct SD handling, fewer full-frame passes and reliable queueing. [[10]](https://docs.nvidia.com/video-technologies/video-codec-sdk/13.1/ffmpeg-with-nvidia-gpu/index.html) [[22]](https://github.com/egor-fedorov/trtvideo) [[51]](https://github.com/NVIDIA/cuda-rust/blob/main/cuda-oxide/README.md)

> **First decision**
>
> Spend one test cycle on cadence and one on 2× model choice before writing a CUDA kernel. Use 1080-line delivery for the comparison, then allow 720 or 960 lines when higher resolution adds no visible benefit.

### Reading guide

Pages 2–7 cover prior work and restoration. Pages 8–16 compare products, models, speed and hardware. Pages 17–20 cover testing and costs. Pages 21–22 list the original sources.

**Update, 25 December 2026  /  Pages 23–24 evaluate NVIDIA VSR, DLSS and video generation.**

## 2. Findings before this report

**The recurring goal was a permanent, natural-looking viewing copy for Plex, with a local batch queue and the option to inspect difficult scenes.**

| What was found | How it changes this plan |
|---|---|
| Video2X 6.4.0 rejects the hardware-device name nvdec, and its anime default is a poor match for live action. | Keep Video2X as an alternate. FFmpeg uses the CUDA device type. Verify the selected decoder and filter graph. [[10]](https://docs.nvidia.com/video-technologies/video-codec-sdk/13.1/ffmpeg-with-nvidia-gpu/index.html) [[46]](https://github.com/k4yt3x/video2x) |
| Grainy VHS and DVD rips need their motion preserved. | Keep the entire primary path runnable without Maxine. Disable synthetic frame interpolation. |
| Faces, latent upscalers and 1080p versus 4K are the open picture questions. | Use a dialogue scene and titles as test material. Treat latent upscaling as an experiment requiring a separate encode and decode path. |
| Persistent GPU workers, PyNvVideoCodec and TensorRT suit larger video systems. | Restoration must process every intended frame in order, even if analytics normally sample. |
| SPAN, RealBasicVSR, Videnoa, RAVE, trtvideo and diffusion models are the current candidates. | Benchmark the GPU worker independently of the web UI. Keep a slower exception queue and test the weight licenses separately. |

### What the evidence can support

There is one concrete Video2X failure and several proposed designs, and no reproducible end-to-end upscaling measurement for this workstation.

> **Scope of the evidence**
>
> This review uses public documentation, project reports and a new synthetic FFmpeg experiment. No private episode or homelab GPU was available for benchmarking. Proposed settings and acceptance thresholds are starting values.

## 3. Choose the motion treatment first

**A file marked 29.97 fps could contain film, interlaced video, blended fields or already progressive pictures. The wrong choice can make a sharp upscale unpleasant to watch.**

### Inspect before routing

Read stream and chapter metadata, sample idet at several points, then step through a moving edge, a cut and the end credits. Compare two field orders at normal speed. Backward-forward motion on a steady pan often exposes wrong parity. Treat flags and idet as evidence only. [[1]](https://ffmpeg.org/ffprobe.html) [[3]](https://ffmpeg.org/ffmpeg-filters.html)

| What is visible | Treatment | Intended timeline |
|---|---|---|
| Progressive or soft pulldown | If the decoder already emits clean unique film frames and the timing agrees, pass those pictures through. | Keep decoded presentation times. Avoid a second decimation. |
| Stable hard 3:2 film | Match fields, inspect residual combs, then remove the repeated frame. Test two matching settings. [[3]](https://ffmpeg.org/ffmpeg-filters.html) | 30000/1001 coded frames/s to 24000/1001 unique frames/s. Same running time. |
| True interlaced motion | Use field-rate BWDIF or QTGMC with verified parity. Each field represents a different instant. [[3]](https://ffmpeg.org/ffmpeg-filters.html) [[5]](https://wiki.selur.net/index.php?title=Vapoursynth_QTGMC) | 29.97 to 59.94p or 25 to 50p. No invented motion between fields. |
| PAL film or 2:2 | Weave or match complementary fields from the same instant when verified. Check edits and titles. | Normally 25p. Do not automatically retime PAL audio to 24p. |
| Hybrid show, ads or titles | Split only at verified cadence changes. Preserve timestamps, or use a reviewed field-rate fallback on uncertain sections. | Never apply one-in-five removal across genuine video. Check joins. |
| Blended or baked-in combs | Try a field repair only on representative shots. Seek a better source when lines were resized or fields blended. | Keep an unchanged reference. Reject ghosting and extra judder. |

> **Why this matters for speed**
>
> Proper inverse telecine removes 20% of the coded frames before inference. True NTSC video at field rate needs 2.5 times as many output frames per second of program as 23.976p film.

## 4. When 120 frames still look wrong

**Five routes produced the correct frame count. The number of pictures that matched the source exactly ranged from 60 to 120.**

### Controlled experiment on this workspace

I generated 120 moving test-pattern frames at 720 × 480 and 24000/1001 fps. FFmpeg applied a top-field-first 2:3 pattern to create 150 frames at 30000/1001 fps. Both files used lossless FFV1. After reversing the cadence, I compared each decoded 8-bit YUV frame to the original at the same index using framemd5. [[2]](https://ffmpeg.org/ffmpeg.html) [[3]](https://ffmpeg.org/ffmpeg-filters.html)

| Recovery method | FFV1 matches / 120 | MPEG-2 luma PSNR, dB |
|---|---:|---:|
| Drop every fifth | 60 | 30.51 |
| Decimate only | 73 | 31.45 |
| Match with comb fallback | 113 | 43.09 |
| Simple field matching | 120 | 44.20 |
| Known pattern + copy | 120 | 44.15 |

### What changed the result

Blindly discarding the fifth frame left mixed fields. Duplicate removal alone also missed original images. Field matching recovered far more of the source. On this clean pattern, the extra comb-detection and fallback deinterlacing path changed seven pictures that the simpler match reproduced exactly.

A second test compressed the 150-frame clip as interlaced MPEG-2 at a 3.5 Mb/s target. Luma PSNR against the original rose from 30.51 dB for blind removal to 44.20 dB for simple matching. The fixed-pattern control assumes the starting phase is known.

> **Limit of the test**
>
> Three FFmpeg 7.1.6 runs reproduced both results. The fixed-pattern control was unstable with direct in-graph scoring. The kit isolates those stages using temporary raw frames. The pattern has no edits, mixed cadence or tape damage. A real episode can reverse the ranking.

Run cadence_experiment.py to reproduce the chart. Use exact hashes only on the lossless path. On actual shows, check motion through cuts and credit rolls.

## 5. Keep faces, color and timing intact

**Use three pieces of geometry for every job. Record the stored dimensions, the pixel shape and the intended display rectangle.**

### An anamorphic DVD worked example

For an uncropped frame, display aspect ratio equals width divided by height times sample aspect ratio. A 720 × 480 raster has a 3:2 storage ratio. Its intended display may be 4:3 or 16:9. Decide how much of the raster is active before applying that formula. [[1]](https://ffmpeg.org/ffprobe.html) [[4]](https://www.vapoursynth.com/doc/functions/video/resize.html)

| Verified source | First 2× result | Square-pixel delivery options |
|---|---|---|
| 720 × 480, full 4:3, SAR 8:9 | 1440 × 960 at SAR 8:9 | 1280 × 960 or 1440 × 1080. Center in 1920 × 1080 only for clients needing side bars. |
| 720 × 480, full 16:9, SAR 32:27 | 1440 × 960 at SAR 32:27 | 1920 × 1080. Test square-pixel preparation first if the model distorts shapes. |
| 720 × 576, full 4:3, SAR 16:15 | 1440 × 1152 at SAR 16:15 | 1440 × 1080 after a small vertical reduction or 960 × 720 for softer material. |

The examples assume the full raster is active. An analog transfer with a 704-pixel clean aperture, a letterboxed film or an edge mask needs its own crop and pixel shape. Inspect a circle, the actors and caption safe areas. Avoid automatic stretching.

### Color conversion has to change the samples

Record matrix, transfer, primaries, range and chroma siting independently. Inspect untagged SD as a possible BT.601-family source. Compare known bars, skin and neutral patches. Preserve supported tags or explicitly transform to BT.709, then tag the transformed result. Merely relabeling shifts colors. Use field-aware chroma handling before vertical resize. [[3]](https://ffmpeg.org/ffmpeg-filters.html) [[4]](https://www.vapoursynth.com/doc/functions/video/resize.html)

> **Timeline contract**
>
> Keep rational PTS and duration for each output picture. Preserve the original audio offset and chapter clock. If cropping or timing changes, test subtitle placement, forced flags and embedded captions. Retain a sidecar for any data the target container cannot carry. [[2]](https://ffmpeg.org/ffmpeg.html)

## 6. DVD and compressed television

**First determine whether the show needs a model at all. A clean transfer may benefit most from correct cadence, a careful resize and a restrained encode.**

| Trial | Processing order | Decision |
|---|---|---|
| D0 | Correct motion, then Lanczos at target geometry. Use the same codec and display pipeline as the AI candidates. | Keep this as the fallback and blind reference for each scene. |
| D1 | After motion correction, apply 2xLiveActionV1_SPAN once. Start on the original progressive raster. Convert to final display geometry once. [[25]](https://github.com/jcj83429/upscaling/blob/main/2xLiveActionV1_SPAN/README.md) | Check lettering, skin and ringing on high-contrast edges. Some source noise will remain. |
| D2 | Use identical input with RealESRGAN_x2plus. This general image model is the heavier spatial control. [[27]](https://github.com/xinntao/Real-ESRGAN) | Reject smoother faces, invented patterns or frame-to-frame texture changes. |
| D3 | For noisy or blocky scenes, try one weak cleanup pass before D1. Compare against D1 alone and cleanup alone. | Disable cleanup when it removes hair or fabric. Keep the lighter pass on a tie. |
| D4 | If spatial models shimmer, compare RealBasicVSR ×4 reduced to the same delivery size. [[31]](https://github.com/ckkelvinchan/RealBasicVSR) [[32]](https://arxiv.org/abs/2111.12704) | Test isolated shots and a long sequence. Inspect context boundaries and memory. |

### Why the small model goes first

LiveActionV1 was trained against compression, chroma resampling, blur, ringing and text artifacts. Its author explicitly excludes noise removal as a goal, warns about oversharpening and calls out VHS limitations. The listed codecs do not establish performance on MPEG-2 DVD. Compare it with D0. [[25]](https://github.com/jcj83429/upscaling/blob/main/2xLiveActionV1_SPAN/README.md)

The author lists Apache-2.0 while OpenModelDB lists CC BY-NC-SA 4.0. Preserve the exact artifact, hash and terms. Hold commercial use until the discrepancy is resolved. [[25]](https://github.com/jcj83429/upscaling/blob/main/2xLiveActionV1_SPAN/README.md) [[26]](https://openmodeldb.info/models/2x-LiveActionV1-SPAN)

> **Do not add a second lossy encode by accident**
>
> trtvideo emits the integer-scale result and encodes it. Retain the correct SAR for playback, or bring final geometry correction into the worker before NVENC. For a bake-off needing exact dimensions, use a lossless frame path to the final encoder and cost that path separately. [[22]](https://github.com/egor-fedorov/trtvideo) [[23]](https://github.com/egor-fedorov/trtvideo/blob/main/docs/MODEL_CONTRACT.md)

## 7. VHS and analog home recordings

**Work on stability and motion at the captured resolution. A model can sharpen head-switching noise and chroma trails as easily as it sharpens a face.**

| Symptom | First action | What to inspect |
|---|---|---|
| Bottom-edge tearing | Check for VHS head switching. Mask a narrow verified edge on the viewing copy only. [[6]](https://www.avartifactatlas.com/artifacts/head_switching_noise.html) | No lost captions. No vertical stretch after masking. |
| Waving lines or unstable sync | If tape survives, compare a better playback and time-base-corrected capture before extensive software repair. [[7]](https://library-indigitization-2020.sites.olt.ubc.ca/files/2025/06/10_NTSC_Video_Digitization_System_Guide.pdf) | Vertical posts and title cards. A rigid stabilizer cannot undo all line timing errors. |
| Colored trails or offsets | Test small measured chroma alignment and weak chroma-only cleanup. Preserve field structure and edges. | Red lettering, lips and black-and-white boundaries. |
| Real field motion | Compare BWDIF send_field with QTGMC Fast and Medium. Avoid extra denoise on the first comparison. [[3]](https://ffmpeg.org/ffmpeg-filters.html) [[5]](https://wiki.selur.net/index.php?title=Vapoursynth_QTGMC) | Pans, fingers, thin diagonals and motion trails at 50 or 59.94p. |
| Remaining tape texture | Compare cleanup plus Lanczos with 2× VHS2HD. Evaluate NTSC separately because that checkpoint targets PAL. [[28]](https://openmodeldb.info/models/2x-VHS2HD) | Texture stability, haloing and false detail during faces in motion. |
| Bursts or severe damage | Try TAPE on a shot with similar clean frames. Set --preprocess-mode none for an uncropped test if it fits. [[29]](https://github.com/miccunifi/TAPE) [[30]](https://github.com/miccunifi/TAPE/blob/main/LICENSE) | Wrong references, missing borders, pasted texture. Reject changed identities. |

### A practical stopping rule

On an especially soft capture, compare 960 × 720, 1280 × 960 and 1440 × 1080 for a 4:3 picture at the same screen size. Choose the smallest output that looks equally good from the couch. A clean field-rate 720-line copy can be the best use of storage.

> **Tape-specific constraint**
>
> TAPE selects reference frames and defaults to a crop in its real-world script. Its repository carries a noncommercial license. Treat it as an isolated research test. The approach is a useful clue for repairing repeated shots. [[29]](https://github.com/miccunifi/TAPE) [[30]](https://github.com/miccunifi/TAPE/blob/main/LICENSE)

## 8. What the paid tools buy you

**Use one commercial reference render to decide whether the open workflow is good enough. Test the same scenes, motion treatment and final display size before paying for long runs.**

| Product | Price or access observed | Useful comparison for this archive |
|---|---|---|
| Topaz Video [[57]](https://www.topazlabs.com/topaz-video) [[58]](https://docs.topazlabs.com/topaz-video/filters/enhancement) [[59]](https://docs.topazlabs.com/topaz-video/system-requirements) | A $39/month option was shown. Desktop requirements cover Windows and macOS. Some models are cloud-only. | Test Dione TV on analog interlace and Proteus on progressive. Add Iris only to test face fidelity. Use a locally available Starlight model on one difficult scene if worthwhile. |
| DaVinci Resolve Studio [[60]](https://www.blackmagicdesign.com/products/davinciresolve/studio) | $295 on the US page. Linux, Windows and macOS. | Interactive reference for color correction, temporal noise reduction and Super Scale. Good for the few recordings worth grading by hand. |
| AVCLabs Video Enhancer AI [[61]](https://www.avclabs.com/special-offer/purchase-video-enhancer-ai.html) | Windows or Mac. Listed $119.95/year or $299.90 perpetual before promotional discounts. | Optional consumer workflow comparison. It adds little to the first Linux integration test. |
| NVIDIA Maxine VFX [[18]](https://docs.nvidia.com/maxine/vfx/latest/LinuxVFXSDK/GetStartedonLinux.html) [[19]](https://docs.nvidia.com/maxine/vfx/latest/Filters/VideoSuperResolution.html) [[20]](https://github.com/NVIDIA-Maxine/VFX-SDK-Samples) | Proprietary SDK. Public docs and samples. Local entitlement and distribution terms unverified. | Worth a short test if obtainable. Linux VSR accepts CUDA buffers. The standard and high-bitrate modes cover different input quality. |
| RTX Video SDK [[21]](https://developer.nvidia.com/rtx-video-sdk) | NVIDIA application integration path. | Use for a preview comparison if available. For a Linux export worker, start with the documented Maxine VFX path or an open model. |

### The useful product comparison

For a raw interlaced test let each product perform its own deinterlacing. For the model-only test give all products the same progressive frames. Disable extra interpolation, HDR conversion and face enhancement on the main pass. Measure operator time as well as render time.

> **Purchase decision**
>
> If an inexpensive workflow ties Topaz on routine episodes, keep that workflow. If paid software consistently wins on a few irreplaceable scenes, reserve it for those. Prices are a US snapshot on 24 December 2026. Verify the billing term and local model access before subscribing.

## 9. Which projects to run and reuse

**The kit catalogs 31 GitHub projects. trtvideo and RAVE each showed three stars at review time. Benchmark their code and test failure recovery before trusting the queue. [[22]](https://github.com/egor-fedorov/trtvideo) [[44]](https://github.com/CalvinSturm/rave)**

| Project | Best use | Integration boundary |
|---|---|---|
| trtvideo [[22]](https://github.com/egor-fedorov/trtvideo) [[23]](https://github.com/egor-fedorov/trtvideo/blob/main/docs/MODEL_CONTRACT.md) | First throughput baseline. GPU-resident TensorRT with FFmpeg remux. Apache-2.0 source. | Per-frame, fixed size and batch one. Requires progressive input. Validate a pinned revision against real SD. |
| Videnoa [[43]](https://github.com/ControlNet/videnoa) | First web demo. Rust and React, Docker controller and workers, batch presets, ONNX and TensorRT. | AGPL-3.0. Included SR workflows focus on Real-ESRGAN and RealCUGAN. Check model extensibility and access controls. |
| RAVE [[44]](https://github.com/CalvinSturm/rave) | MIT Rust engine reference. Bounded NVIDIA pipeline, strict copy checks and JSON progress. | Small project. Test codec coverage and provider fallback. Include encoding in benchmark runs. |
| VapourSynth and vs-mlrt [[4]](https://www.vapoursynth.com/doc/functions/video/resize.html) [[45]](https://github.com/AmusementClub/vs-mlrt) | Scriptable filter reference with TensorRT support. Add a maintained QTGMC implementation. [[5]](https://wiki.selur.net/index.php?title=Vapoursynth_QTGMC) | Check plugin versions and host transfers. vs-mlrt is GPL-3.0. Keep this available for hard sources. |
| Video2X [[46]](https://github.com/k4yt3x/video2x) | Easy cross-platform comparison. ncnn and Vulkan handle inference. | Its GPU path differs from a CUDA surface pipeline. Choose a general live-action model. |
| REAL Video Enhancer [[47]](https://github.com/TNTwise/REAL-Video-Enhancer) | Desktop A/B tests for restoration and upscaling. AGPL-3.0. | Use to shortlist models and operator settings. Verify its exact inference backend. |
| TheAnimeScripter [[48]](https://github.com/NevermindNilas/TheAnimeScripter) | An alternate accelerated CLI used by trtvideo in comparisons. | Match model hashes and the full encode. Keep anime defaults out of the live-action trial. |
| NVEncC and Unmanic [[49]](https://github.com/rigaya/NVEnc) [[50]](https://github.com/Unmanic/unmanic) | Explore a second encoding CLI and library queue design. | Check the Linux build for each filter. Use an isolated copy for automation tests. |

> **Engineering choice**
>
> Start with trtvideo and a CPU-assisted restoration path. Borrow RAVE's test ideas. Use Videnoa to study the operator workflow before deciding whether a dedicated Svelte screen saves time.

## 10. Which upgrades deserve a trial

**Once a light 2× model works, compare one temporal method and one generative method on its worst shots. A frame model cannot use adjacent pictures to disambiguate detail.**

| Candidate | What it adds | Limit or test |
|---|---|---|
| FastDVDnet [[33]](https://github.com/m-tassano/fastdvdnet) | Temporal denoising before scaling. Its published examples include Gaussian noise. | Use against synthetic noise and a real low-light clip. Test DVD blocks separately. |
| RealBasicVSR [[31]](https://github.com/ckkelvinchan/RealBasicVSR) [[32]](https://arxiv.org/abs/2111.12704) | Cleaning plus multi-frame propagation. The released ×4 route is a useful temporal control. | Measure peak memory and scene joins. For SD, the intermediate has four times the pixels of a 2× result. |
| TSPANv2 [[34]](https://github.com/Kim2091/TSPANv2) | A practical architecture experiment for lightweight temporal SR. PyTorch, ONNX and TensorRT paths. | A suitable licensed live-action checkpoint is unverified. Treat training as a separate project. |
| BasicVSR++, VRT and RVRT [[35]](https://github.com/JingyunLiang/VRT) [[36]](https://github.com/JingyunLiang/RVRT) [[37]](https://github.com/open-mmlab/mmagic/blob/main/configs/basicvsr_pp/README.md) | Research controls for propagation and temporal attention. | Match degradation to source. VRT and RVRT carry noncommercial restrictions. Test export and custom operators. |
| FlashVSR and FlashVSR+ [[38]](https://github.com/OpenImagingLab/FlashVSR) [[39]](https://github.com/OpenImagingLab/FlashVSR_Plus) | One-step diffusion. Plus offers sparse or SDPA attention. Its authors report untiled 4K on a 24 GB 4090. | Measure on a 48 GB card first. Log attention backend, memory and speed. The 4090 claim gives no A6000 rate. |
| SwiftVR [[40]](https://github.com/H-oliday/SwiftVR) | Authors report about 26 fps at 1080p on a 5090. Try on one difficult shot. | Separate research terms for weights. No direct Ampere projection. |
| SeedVR2 [[41]](https://github.com/ByteDance-Seed/SeedVR) | Start with the 3B variant as a high-effort texture comparison. | Check repeatability with fixed seed, mouth motion and cloth detail. Keep outside bulk processing. |
| Kandinsky VSR 2.0 [[42]](https://github.com/kandinskylab/kandinsky-video-sr) | Current 2×, 2.25× and 4× alternative. A 2.25× factor maps a 480-line picture to 1080 lines. | The reference CLI converts cadence and trims length. Use only on test excerpts unless adapted to preserve every timestamp. |

Keep generative face reconstruction, automatic colorization and RIFE-style interpolation off by default. For old television, a plausible new tooth, badge number or subtitle is an error.

## 11. How much can model choice matter?

**On the same published RTX 3090 workload, SPAN processed about nine times as many frames per second as RealESRGAN_x2plus.**

| 2× upscale from 720p input | project-reported fps |
|---|---:|
| RTX 3090    /    SPAN | 55.782 |
| RTX 3090    /    Real-ESRGAN | 6.216 |
| RTX 4090    /    SPAN | 100.149 |
| RTX 4090    /    Real-ESRGAN | 10.443 |

### What the published numbers cover

The trtvideo authors timed the full process, including startup, decode, color conversion, model inference, encoding, flush and mux. Their 720p test is 1280 × 720 to 2560 × 1440. The 1080p rows end at 4K. Both models were run in the published benchmark environment, which differs from the current development image. [[22]](https://github.com/egor-fedorov/trtvideo) [[24]](https://github.com/egor-fedorov/trtvideo/blob/main/benchmarks/methodology.md)

| Published 1080p input | SPAN, fps | Real-ESRGAN, fps | Ratio |
|---|---|---|---|
| RTX 3090 | 26.181 | 2.795 | 9.37× |
| RTX 4090 | 48.569 | 4.469 | 10.87× |

### The more useful comparison for Rust

For 720p SPAN on the 3090, the fastest alternative reached 55.174 fps versus 55.782 for trtvideo. The authors attributed 5.92 versus 0.56 CPU cores to those runs. An end-to-end speed tie can still free CPU capacity for field matching or tape cleanup. [[22]](https://github.com/egor-fedorov/trtvideo)

> **Transfer limit**
>
> These are project-reported results on different cards. Do not multiply FPS by the pixel ratio to estimate SD performance. Field rate, preprocessing, small-frame launch overhead, codec, memory traffic and storage can change which stage limits throughput.

## 12. Use the GPUs the system detects

**Target the HP Z840 running Ubuntu 24.04 with 24 physical cores, 512 GB RAM and a large storage array. Recheck active cards, NUMA placement and available disk before sizing the queue.**

| Reported device | Video engines | Recommended first assignment |
|---|---|---|
| RTX A6000, 48 GB each, two reported | 2 NVDEC, 1 NVENC per GPU, SM 8.6 [[8]](https://developer.nvidia.com/video-encode-decode-support-matrix) [[9]](https://developer.nvidia.com/cuda/gpus) | If visible, run independent episodes. Put a temporal model on one and the spatial queue on the other before testing concurrency. |
| RTX 3080 Ti, 12 GB | 1 NVDEC, 1 NVENC, SM 8.6 [[8]](https://developer.nvidia.com/video-encode-decode-support-matrix) [[9]](https://developer.nvidia.com/cuda/gpus) | Run one light full-frame stream. Build its own engine. Reserve VRAM for displays. This is the minimum viable machine. |
| DGX Spark, GB10 | Separate ARM64 platform, SM 12.1 [[9]](https://developer.nvidia.com/cuda/gpus) [[14]](https://docs.nvidia.com/deeplearning/tensorrt/latest/getting-started/support-matrix.html) | Optional research worker. Rebuild binaries and engines. trtvideo documents a Linux x86-64 production path. Do not include Spark in capacity planning yet. [[22]](https://github.com/egor-fedorov/trtvideo) |

### Two historical readings matter

All three cards appeared in an August 2025 container snapshot. On 25 April 2026 only the 3080 Ti appeared in the reported PCI inventory. Neither reading establishes the current state. Query the host and the intended worker container. If they disagree, fix device visibility before measuring parallel throughput.

### Preflight before a long run

- Compare GPU UUIDs and PCI addresses with nvidia-smi topo -m. Prefer a nearby CPU node for a worker's pinned buffers. Recheck placement after hardware changes.

- Expose one card per worker with compute, utility and video driver capabilities. Verify an actual decode, CUDA filter and HEVC encode in the same image. [[10]](https://docs.nvidia.com/video-technologies/video-codec-sdk/13.1/ffmpeg-with-nvidia-gpu/index.html) [[17]](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/docker-specialized.html)

- Record the driver, FFmpeg build, TensorRT, CUDA runtime, weights and image digest. CUDA 13.x TensorRT packages list R580 as a minimum branch. Check the exact build, plugins and generated PTX on each card. [[14]](https://docs.nvidia.com/deeplearning/tensorrt/latest/getting-started/support-matrix.html)

> **Capacity rule**
>
> Start one worker on each available card. Try two concurrent jobs on a card only after a single-job trace shows headroom. Stop adding jobs when combined finished minutes flatten or thermal or memory pressure rises.

## 13. Keep eligible frames on one GPU

**A fast path needs compatible pixel formats, motion treatment and model inputs. A deliberate upload after CPU restoration is often the right choice for difficult footage.**

| Stage | Progressive or verified video | Film or damaged capture |
|---|---|---|
| Read and decode | Demux on CPU. Query NVDEC for codec, chroma, bit depth and dimensions. Decode into CUDA surfaces. [[11]](https://docs.nvidia.com/video-technologies/video-codec-sdk/13.1/nvdec-video-decoder-api-prog-guide/index.html) | Use software decode for DV, FFV1 or unsupported profiles. Do not download a decoded GPU frame solely to feed a CPU graph. |
| Correct motion | Progressive pass-through or CUDA BWDIF on intact fields. Check the decoder has not already deinterlaced. | Run fieldmatch and decimate for proven film, or verified QTGMC for true video. Apply selective cleanup at SD. |
| Prepare input | Convert pitched NV12 to normalized RGB at the required shape and range. Keep on device. | Upload once from a bounded pinned pool. Preserve native 4:2:2 until a deliberate conversion if the capture supports it. |
| Restore | Invoke cached TensorRT on a CUDA stream. Apply a temporal model only with correct shot state. | Use the same downstream worker or a dedicated temporal adapter. Record every host crossing. |
| Finish | Resize to final geometry, convert and pack NV12 or P010, then submit to NVENC. [[10]](https://docs.nvidia.com/video-technologies/video-codec-sdk/13.1/ffmpeg-with-nvidia-gpu/index.html) [[12]](https://docs.nvidia.com/video-technologies/video-codec-sdk/13.1/nvenc-video-encoder-api-prog-guide/index.html) | Preserve the corrected timeline. Copy compatible original audio, chapters, subtitles and attachments. Verify mux. |

### Pick the right boundary

trtvideo is the spatial comparator. Its documented input requires one progressive main track, a compatible codec and matching static dimensions. It cannot consume a temporal graph as-is. For CPU-filtered frames, keep the integrated worker in memory or use a VapourSynth prototype. Avoid an extra compressed intermediate just to reach NVDEC. [[22]](https://github.com/egor-fedorov/trtvideo) [[23]](https://github.com/egor-fedorov/trtvideo/blob/main/docs/MODEL_CONTRACT.md) [[45]](https://github.com/AmusementClub/vs-mlrt)

> **An NVIDIA-specific experiment**
>
> If accessible, test Maxine VSR Medium (2) versus High (3) at matched scale. Level 0 is bicubic. Denoise and deblur modes retain dimensions. Linux VSR lists 570.190+, 580.82+ or 590.44+ branches. Test the actual installed driver and packed RGBA input. [[18]](https://docs.nvidia.com/maxine/vfx/latest/LinuxVFXSDK/GetStartedonLinux.html) [[19]](https://docs.nvidia.com/maxine/vfx/latest/Filters/VideoSuperResolution.html)

## 14. Manage GPU buffers safely in Rust

**Start with a Rust supervisor that can launch a pinned external worker. Replace the frame path only after you can reproduce its quality and wall time.**

### Proposed interfaces for OpenProcessor

| Rust module | Owns | Invariant to test |
|---|---|---|
| media_probe | libavformat stream inventory, rational clocks, packet index, color tags and a reviewed route. | Keeps unknowns explicit. No inference from file extension alone. |
| decode | libavcodec CUDA hardware frames or a narrow Video Codec SDK wrapper. One primary context per device. | The stream and loaded libraries use the same device context. Track pitch and crop offsets. |
| restore | One warmed engine cache per GPU. Initially direct TensorRT through a small C ABI, or ORT with device I/O binding. | Each concurrent execution has its own execution context and buffers. Report provider fallback. [[15]](https://docs.nvidia.com/deeplearning/tensorrt/latest/performance/best-practices.html) [[16]](https://onnxruntime.ai/docs/execution-providers/TensorRT-ExecutionProvider.html) |
| timeline | Present-order frame IDs, source PTS, output PTS, durations, shot ID and field provenance. | Keep the encoder time base explicit. Never reconstruct VFR from an average rate. |
| encode_mux | Registered input pool, bitstream drain, packet order, original side streams and validation. | A buffer stays reserved until the encoder is finished. Drain delayed pictures before finalizing. [[12]](https://docs.nvidia.com/video-technologies/video-codec-sdk/13.1/nvenc-video-encoder-api-prog-guide/index.html) |

### How to overlap work without reusing a live surface

Use bounded queues and CUDA events between conversion, inference and packing. A decoder mapping is a lease. Release it after the last GPU reader completes. To free a scarce mapping early, write the conversion result into an owned tensor. For Python adapters, pass device tensors through DLPack and respect producer lifetimes. [[13]](https://docs.nvidia.com/video-technologies/pynvvideocodec/pynvc-api-prog-guide/using_pynvvideocodec_apis.html) Use a dedicated thread to drain synchronous Linux NVENC output. A CUDA event on the producer alone does not signal encoder completion. [[11]](https://docs.nvidia.com/video-technologies/video-codec-sdk/13.1/nvdec-video-decoder-api-prog-guide/index.html) [[12]](https://docs.nvidia.com/video-technologies/video-codec-sdk/13.1/nvenc-video-encoder-api-prog-guide/index.html)

> **Reuse with care**
>
> RAVE is a useful strict-mode prototype. shiguredo/nvcodec-rs documents 8-bit NV12 decode and leaves MPEG-2 out of its listed decoder set. Test low-level bindings or FFmpeg for DVD coverage. Use cudarc for host calls where it fits the existing stack. [[44]](https://github.com/CalvinSturm/rave) [[52]](https://github.com/chelsea0x3b/cudarc) [[53]](https://github.com/shiguredo/nvcodec-rs) [[64]](https://github.com/rust-av/nvidia-video-codec-rs)

## 15. Where custom kernels might pay

**Measure the time each operation occupies on the critical path. A faster conversion helps only if the worker is waiting on it.**

### Baseline to beat

For supported limited-range BT.709 with dense FP32 bindings, trtvideo already uses two fused CUDA kernels. Other SDR conversions use CV-CUDA. Its media contract also recognizes common SD matrices. An SD conversion experiment is more informative than replicating its existing HD path. [[22]](https://github.com/egor-fedorov/trtvideo) [[54]](https://github.com/CVCUDA/CV-CUDA)

| Proposed kernel | Operations to combine | Proof required |
|---|---|---|
| 1. Prepare SD input | Read strided NV12 or planar YUV. Respect range, chroma position and the chosen matrix. Normalize and store RGB NCHW FP16 or FP32. | Compare luma ramps, color bars and padded pitch with a high-precision CPU implementation. |
| 2. Pack output | Resample the model result into the target display rectangle, apply the selected color transform and form 4:2:0 with proper chroma filtering. | Compare against a two-pass reference. Check fine red text and transitions to black. Test NV12 and P010 separately. |
| 3. Optional residual blend | For a same-sized baseline B and neural output N, evaluate B + a × (N − B), with a fixed within a shot. | Test a = 0, 0.35, 0.65 and 1. Match the color space. Reject pulsing, smearing and halos. |

### Portability and fallback

NVIDIA describes cuda-oxide as alpha. Pin the Rust toolchain and backend commit, run cargo oxide doctor, then compile and test SM 8.6 artifacts on each Ampere card. Keep the ordinary CUDA or CV-CUDA implementation available. Use a separate build for Spark. [[9]](https://developer.nvidia.com/cuda/gpus) [[51]](https://github.com/NVIDIA/cuda-rust/blob/main/cuda-oxide/README.md)

> **The ceiling is calculable**
>
> If conversion takes 12% of serial wall time and a kernel halves it, speedup is 1 / (0.88 + 0.06) = 1.064×. Overlap can reduce that gain further. Set a proposed adoption bar of 10% end-to-end gain or a documented capacity or fidelity benefit.

Do not rewrite the convolution stack first. Compare the same binary inside and outside Docker with identical device access, clocks, storage, models and timing windows.

## 16. A season queue for OpenProcessor

**Review a few representative scenes first. Apply an approved profile only to episodes with matching geometry, cadence and source characteristics.**

### Operator workflow

- Select a library subtree and collect codec, field, color and subtitle evidence. Group by transfer characteristics. Flag exceptions within the same season.

- Show synchronized A/B playback, a native-pixel crop and a full-screen toggle. Use identical preview encodes. Add controls for motion route, parity, cleanup, model, strength and target shape.

- Require a profile version for submission. Show ETA from recent successful jobs on that source class and GPU. Display waiting, running, review, fallback and failed counts separately.

| Proposed endpoint | Behavior |
|---|---|
| POST /v1/restores/probes | Accept a media ID. Return stream facts, sampled windows, warnings and candidate routes. Avoid passing arbitrary paths or shell commands. |
| POST /v1/restores/previews | Accept a profile revision and time ranges. Decode context before the visible window. Return A/B assets and a common source-time map. |
| POST /v1/restores/jobs | Submit media IDs, immutable profile hash, output policy and priority. Deduplicate identical source revisions and requested derivatives. |
| GET /v1/restores/jobs/{id} | Return stage, GPU UUID, source seconds completed, speed, ETA, warnings, artifacts and validation status. |
| POST /v1/restores/jobs/{id}/cancel | Stop admitting frames. Drain or discard the partial derivative and expire the worker lease. Never touch the master. |

### Recovery and publication

Use the existing Svelte UI and Postgres registry where available. A worker claims a lease with heartbeat and bounded retries. Write to a unique staging path beside the final destination. Verify, flush and publish with no-clobber semantics. Link the derivative to the original media ID with a manifest. Use the queue for IDs and progress only.

> **Start at episode granularity**
>
> Retry an entire episode first. Add shot checkpoints only for costly models. Decode from an earlier keyframe, warm temporal context, trim overlaps by source time and reset state at real cuts. Candidate cut detection still needs verification. [[62]](https://github.com/Breakthrough/PySceneDetect/blob/main/scenedetect/detectors/content_detector.py)

## 17. A pilot that answers three questions

**Which treatment looks best, which one meets the deadline, and which part of the workflow is worth rewriting?**

### Freeze a representative set

Select 24 clips of 20 seconds, eight minutes total. Include six clean DVD or digital scenes, six film transfers with edits or pulldown, six true interlaced recordings and six damaged tape or difficult home-video scenes. If a group is missing, replace it and record the change. Cover dark faces, camera pans, credit rolls, logos, crowds and hard cuts.

Choose four tuning clips and two held-out clips per group from different episodes or capture sessions. Keep related shots together. Archive the exact time ranges, crop, reference timestamps, source revision and machine configuration. Avoid choosing a model on the held-out scenes.

| Test | Hold constant and vary | Decision |
|---|---|---|
| 1. Motion | Same source windows, no AI. Compare verified field order, simple film matching versus fallback and BWDIF versus QTGMC where applicable. | Lock cadence and geometry per source class. Fix sync before any AI test. |
| 2. Picture | Same progressive inputs, reference scale and master-quality encode. Compare D0, SPAN and Real-ESRGAN. Use VHS2HD for tape. Add one temporal model on failures. | Select by blind preference in motion. Reserve expensive alternatives for material they improve. |
| 3. Runtime | Same source, model hash, math precision, resize and codec settings. Compare trtvideo, selected alternative and native prototype on their common supported subset. | Attribute gains to implementation only when the work is equivalent. |

### Timing protocol

Build engines outside measured runs and record build time. Log the first cold run separately. Rotate comparison order across three warmed trials, then run five if spread exceeds 5% of the median. Report median and range. Profile a separate run with Nsight Systems. Record GPU utilization, decoder and encoder busy time, peak VRAM, CPU, storage, power and thermal limits. [[15]](https://docs.nvidia.com/deeplearning/tensorrt/latest/performance/best-practices.html) [[24]](https://github.com/egor-fedorov/trtvideo/blob/main/benchmarks/methodology.md)

> **Scale-out check**
>
> Time one full episode per winning profile, then three simultaneous episodes if three cards are available. Divide total accepted source seconds by elapsed wall seconds. Test a restart, duplicate submission and a corrupt file before scheduling a season.

## 18. What qualifies as a better copy?

**Judge the final encoded output in motion. Use these proposed thresholds to start the pilot and adjust them only on the tuning set.**

| Check | Method | Proposed decision |
|---|---|---|
| Preservation | Decode the complete derivative. Reconcile picture count with the route. Compare first and last times, audio offsets, chapters, languages, forced subtitles and closed captions. | Hold for any unintended loss, decode error or unexplained timing change greater than one output frame plus container rounding. |
| Identity and text | Compare matched crops around eyes, teeth, logos, digits and rolling credits. Check playback at normal speed. | Reject new features, changed legible glyphs, strong halos, waxy skin or visible temporal instability. |
| Blind preference | Shuffle A/B labels. Score naturalness, motion, texture and cleanup from 1 to 5. Treat ties as ties. If alone, repeat with new labels on another day. | A first release target is six clear wins among eight held-out clips and zero severe defects. A loss in any class keeps its fallback. |
| Objective diagnostics | On clean HD degraded to SD with known timing, compare aligned PSNR, SSIM and VMAF after a common reconstruction. Measure static-patch flicker and motion-compensated residuals away from cuts. [[55]](https://github.com/Netflix/vmaf) [[56]](https://videoprocessing.ai/benchmarks/video-super-resolution-methodology.html) | Use scores to flag regressions. Recheck grain, motion and text by eye. Never call a higher score against a soft VHS input proof of restored detail. |

### Separate encoding loss from model quality

On the same restored frames, compare HEVC NVENC p5 versus p6 at VBR CQ 17, 19 and 21. Record actual bitrate. Lower CQ generally spends more bits. Then test spatial adaptive quantization and lookahead independently. Compare an 8-bit NV12 output with a true high-precision path to P010 and Main10 where clients support it. Extra bits cannot recreate missing detail. [[8]](https://developer.nvidia.com/video-encode-decode-support-matrix) [[10]](https://docs.nvidia.com/video-technologies/video-codec-sdk/13.1/ffmpeg-with-nvidia-gpu/index.html) [[12]](https://docs.nvidia.com/video-technologies/video-codec-sdk/13.1/nvenc-video-encoder-api-prog-guide/index.html)

> **Delivery policy**
>
> Prefer an MKV viewing copy when it preserves the streams. Test direct playback on the actual Plex client. Produce an H.264/AAC MP4 proxy for browser compatibility if needed. Review embedded CEA captions separately because copying subtitle tracks alone can miss them.

## 19. How long will the archive take?

**Use finished source minutes per wall minute. The same 60 output fps means about 2.5× real time for a film transfer and only 1× for field-rate NTSC video.**

### Sensitivity for 1,000 source hours

The table assumes 80% scheduling availability. Speed is the measured aggregate across active workers while busy. Use these scenarios until the pilot supplies actual rates.

| Aggregate speed | A 22-minute show¹ | Busy hours | Calendar days |
|---|---|---|---|
| 0.5× | 44 min | 2,000 | 104.2 |
| 1× | 22 min | 1,000 | 52.1 |
| 2× | 11 min | 500 | 26.0 |
| 4× | 5.5 min | 250 | 13.0 |
| 8× | 2.75 min | 125 | 6.5 |

¹ The episode column is the average interval between completions at steady state. A single episode runs at its assigned worker's rate. Three workers each running at 1× still need 22 minutes to complete one episode.

### Set a target from the deadline

For 1,000 hours in 30 days at 80% availability, the fleet needs 1.74× while active. Twelve 22-minute episodes in an eight-hour night need 0.55× if all eight hours are usable. Rejected runs, retries and review time reduce actual delivered capacity.

- Calendar days = source hours / (24 × active fraction × measured aggregate speed).

- Decimal GB = 0.45 × average total Mb/s × source hours. At 4, 6 or 10 Mb/s, 1,000 hours adds about 1.8, 2.7 or 4.5 TB. Budget staging and backups separately.

- At a hypothetical 550 W at the wall and $0.15/kWh, a 2× aggregate run takes 500 busy hours, 275 kWh and $41.25 in active electricity. Excludes idle draw, storage, hardware and engineering time.

> **Economic stop rule**
>
> If the validated queue already meets the deadline, consider spending engineering time on exceptions and operator review. A 10% throughput gain at 2× saves about 45.5 active hours per 1,000 source hours.

## 20. The first run on the Z840

> The kit is no longer in this repository. `scripts/motion.sh`, `scripts/compare.sh` and the web app do its work now.

**Unpack the companion kit into a writable directory away from the masters. Its local FFmpeg tests use short video excerpts and create a fresh results directory for each run.**

### 1   Check the host and inspect two sources

```bash
python3 restore_lab.py host
python3 test_lab.py
python3 restore_lab.py scan "/media/pilot" --idet 240 --out runs
```

Review the JSON and play the same windows. Pick a verified progressive clip and a true interlaced clip. Start with the 3080 Ti if it is the only visible GPU. The following examples assume visible device 0. Replace the sample paths and parity to match the recording.

### 2   Establish the non-neural GPU baseline

```bash
python3 restore_lab.py bench "episode.mkv" --backend cuda \
  --route progressive --start 90 --seconds 20 --height 1080 --repeats 3
python3 restore_lab.py bench "tape.mkv" --backend cuda --route bob \
  --parity tff --start 90 --seconds 20 --height 1080 --repeats 3
```

Use the hybrid backend for CPU cadence repair followed by one GPU upload. The kit restricts the benchmark to ordinary SDR 8-bit 4:2:0 clips. It reports timing and basic sanity checks. Its FFmpeg outputs deliberately omit audio and subtitles. Do not use these test files as the final copies.

### 3   Run the model comparison

Follow the kit’s trtvideo runbook to build a static engine for the exact geometry of a short progressive clip. Compare a 2× non-neural run with the 2× model before normalizing both to a common display target. Verify source rights, model provenance and the installed runtime. [[22]](https://github.com/egor-fedorov/trtvideo) [[23]](https://github.com/egor-fedorov/trtvideo/blob/main/docs/MODEL_CONTRACT.md) [[63]](https://docs.nvidia.com/deeplearning/tensorrt/11.5.0/reference/security.html)

### 4   Decide what ships

Approve one viewing profile per transfer type. Pilot a full episode, inspect the opening, edit points and closing credits, then run a small batch overnight. Authorize season runs only for matching source classes. Keep failures and unclassified recordings in review.

> **Verified here**
>
> Nine local checks passed, including both field orders, film frame count, geometry, input preservation, command construction and capacity arithmetic. The synthetic cadence experiment was repeated. NVIDIA execution, model scores and playback on this Plex system remain unmeasured.

## Linked research sources

Sources checked 24 December 2026. Version-sensitive claims refer to the pages reviewed on this date. Code and weight licenses can differ.

| Ref | Source | What it supports |
|---|---|---|
| 1 | [FFprobe manual](https://ffmpeg.org/ffprobe.html) | Stream and frame inspection |
| 2 | [FFmpeg manual](https://ffmpeg.org/ffmpeg.html) | Mapping, sync and stream copy |
| 3 | [FFmpeg filters](https://ffmpeg.org/ffmpeg-filters.html) | idet, fieldmatch, decimate, BWDIF and CUDA |
| 4 | [VapourSynth resize](https://www.vapoursynth.com/doc/functions/video/resize.html) | Matrix, range, chroma placement and fields |
| 5 | [QTGMC in Hybrid](https://wiki.selur.net/index.php?title=Vapoursynth_QTGMC) | Field rate, presets and grain controls |
| 6 | [AV Artifact Atlas](https://www.avartifactatlas.com/artifacts/head_switching_noise.html) | Recognizing head switching noise |
| 7 | [UBC Indigitization](https://library-indigitization-2020.sites.olt.ubc.ca/files/2025/06/10_NTSC_Video_Digitization_System_Guide.pdf) | NTSC capture chain and time base correction |
| 8 | [NVIDIA codec matrix](https://developer.nvidia.com/video-encode-decode-support-matrix) | Per-board codec support and engine counts |
| 9 | [NVIDIA compute capability](https://developer.nvidia.com/cuda/gpus) | Ampere SM 8.6 and GB10 SM 12.1 |
| 10 | [NVIDIA FFmpeg guide](https://docs.nvidia.com/video-technologies/video-codec-sdk/13.1/ffmpeg-with-nvidia-gpu/index.html) | CUDA hardware frames and NVENC |
| 11 | [NVDEC programming guide](https://docs.nvidia.com/video-technologies/video-codec-sdk/13.1/nvdec-video-decoder-api-prog-guide/index.html) | Capability probes, mapping and surfaces |
| 12 | [NVENC programming guide](https://docs.nvidia.com/video-technologies/video-codec-sdk/13.1/nvenc-video-encoder-api-prog-guide/index.html) | External resources, buffering and completion |
| 13 | [PyNvVideoCodec APIs](https://docs.nvidia.com/video-technologies/pynvvideocodec/pynvc-api-prog-guide/using_pynvvideocodec_apis.html) | Decoder choices, DLPack and stream lifetime |
| 14 | [TensorRT support matrix](https://docs.nvidia.com/deeplearning/tensorrt/latest/getting-started/support-matrix.html) | Architectures, runtimes and driver branches |
| 15 | [TensorRT best practices](https://docs.nvidia.com/deeplearning/tensorrt/latest/performance/best-practices.html) | Measure tactics, streams, graphs and overhead |
| 16 | [ONNX Runtime TensorRT](https://onnxruntime.ai/docs/execution-providers/TensorRT-ExecutionProvider.html) | Provider order, engine cache and binding |
| 17 | [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/docker-specialized.html) | GPU selection and video driver capabilities |
| 18 | [Maxine VFX on Linux](https://docs.nvidia.com/maxine/vfx/latest/LinuxVFXSDK/GetStartedonLinux.html) | Qualified GPU families, OS and drivers |
| 19 | [Maxine Video Super Resolution](https://docs.nvidia.com/maxine/vfx/latest/Filters/VideoSuperResolution.html) | Quality selectors, formats and Linux minima |
| 20 | [NVIDIA-Maxine/VFX-SDK-Samples](https://github.com/NVIDIA-Maxine/VFX-SDK-Samples) | Sample integrations, external SDK required |
| 21 | [NVIDIA RTX Video SDK](https://developer.nvidia.com/rtx-video-sdk) | Application enhancement and HDR features |
| 22 | [egor-fedorov/trtvideo](https://github.com/egor-fedorov/trtvideo) | Runtime, commands, timings and media limits |
| 23 | [trtvideo model contract](https://github.com/egor-fedorov/trtvideo/blob/main/docs/MODEL_CONTRACT.md) | Fixed full-frame NCHW, batch one |
| 24 | [trtvideo benchmark method](https://github.com/egor-fedorov/trtvideo/blob/main/benchmarks/methodology.md) | Warm-up, measurement and quality checks |
| 25 | [jcj83429/2xLiveActionV1_SPAN](https://github.com/jcj83429/upscaling/blob/main/2xLiveActionV1_SPAN/README.md) | Author notes, training and limitations |
| 26 | [OpenModelDB LiveActionV1](https://openmodeldb.info/models/2x-LiveActionV1-SPAN) | ONNX and PyTorch links, conflicting terms |
| 27 | [xinntao/Real-ESRGAN](https://github.com/xinntao/Real-ESRGAN) | General 2x checkpoint and inference |
| 28 | [OpenModelDB VHS2HD](https://openmodeldb.info/models/2x-VHS2HD) | PAL-oriented 2x RealPLKSR weights |
| 29 | [miccunifi/TAPE](https://github.com/miccunifi/TAPE) | Reference selection and tape restoration |
| 30 | [TAPE license](https://github.com/miccunifi/TAPE/blob/main/LICENSE) | CC BY-NC 4.0 repository notice |
| 31 | [ckkelvinchan/RealBasicVSR](https://github.com/ckkelvinchan/RealBasicVSR) | 4x checkpoint and sequence controls |
| 32 | [Chan et al., CVPR 2022](https://arxiv.org/abs/2111.12704) | Cleaning and propagation tradeoffs |
| 33 | [m-tassano/fastdvdnet](https://github.com/m-tassano/fastdvdnet) | Temporal video denoising baseline |
| 34 | [Kim2091/TSPANv2](https://github.com/Kim2091/TSPANv2) | Temporal architecture and ONNX export |
| 35 | [JingyunLiang/VRT](https://github.com/JingyunLiang/VRT) | Video restoration transformer |
| 36 | [JingyunLiang/RVRT](https://github.com/JingyunLiang/RVRT) | Recurrent restoration transformer |
| 37 | [MMagic BasicVSR++](https://github.com/open-mmlab/mmagic/blob/main/configs/basicvsr_pp/README.md) | Benchmark models and degradations |
| 38 | [OpenImagingLab/FlashVSR](https://github.com/OpenImagingLab/FlashVSR) | A100 reference and version requirements |
| 39 | [OpenImagingLab/FlashVSR_Plus](https://github.com/OpenImagingLab/FlashVSR_Plus) | Attention options, weights and 4K claim |
| 40 | [H-oliday/SwiftVR](https://github.com/H-oliday/SwiftVR) | Published rates and separate weight terms |
| 41 | [ByteDance-Seed/SeedVR](https://github.com/ByteDance-Seed/SeedVR) | SeedVR2 restoration and inference |
| 42 | [kandinskylab/kandinsky-video-sr](https://github.com/kandinskylab/kandinsky-video-sr) | VSR 2.0 scales and sequence constraints |
| 43 | [ControlNet/videnoa](https://github.com/ControlNet/videnoa) | Web jobs, workflows and ONNX providers |
| 44 | [CalvinSturm/rave](https://github.com/CalvinSturm/rave) | Rust GPU engine and strict copy policy |
| 45 | [AmusementClub/vs-mlrt](https://github.com/AmusementClub/vs-mlrt) | VapourSynth GPU inference backends |
| 46 | [k4yt3x/video2x](https://github.com/k4yt3x/video2x) | Vulkan and ncnn alternative |
| 47 | [TNTwise/REAL-Video-Enhancer](https://github.com/TNTwise/REAL-Video-Enhancer) | Desktop enhancement and comparison |
| 48 | [NevermindNilas/TheAnimeScripter](https://github.com/NevermindNilas/TheAnimeScripter) | Alternate accelerated inference CLI |
| 49 | [rigaya/NVEnc](https://github.com/rigaya/NVEnc) | NVEncC command-line alternative |
| 50 | [Unmanic/unmanic](https://github.com/Unmanic/unmanic) | Library automation and queue reference |
| 51 | [NVIDIA/cuda-rust, cuda-oxide](https://github.com/NVIDIA/cuda-rust/blob/main/cuda-oxide/README.md) | Rust SIMT backend, status and build |
| 52 | [chelsea0x3b/cudarc](https://github.com/chelsea0x3b/cudarc) | CUDA host API bindings and wrappers |
| 53 | [shiguredo/nvcodec-rs](https://github.com/shiguredo/nvcodec-rs) | Codec and surface coverage in Rust |
| 54 | [CVCUDA/CV-CUDA](https://github.com/CVCUDA/CV-CUDA) | GPU image operator alternative |
| 55 | [Netflix/vmaf](https://github.com/Netflix/vmaf) | Full-reference quality and tooling |
| 56 | [MSU VSR benchmark](https://videoprocessing.ai/benchmarks/video-super-resolution-methodology.html) | Fidelity, motion and subjective evaluation |
| 57 | [Topaz Video](https://www.topazlabs.com/topaz-video) | Product, pricing and cloud-only models |
| 58 | [Topaz enhancement guide](https://docs.topazlabs.com/topaz-video/filters/enhancement) | Dione TV, Proteus and input types |
| 59 | [Topaz system requirements](https://docs.topazlabs.com/topaz-video/system-requirements) | Supported desktop operating systems |
| 60 | [DaVinci Resolve Studio](https://www.blackmagicdesign.com/products/davinciresolve/studio) | Super Scale, noise reduction and price |
| 61 | [AVCLabs Video Enhancer AI](https://www.avclabs.com/special-offer/purchase-video-enhancer-ai.html) | Desktop offers, term and price snapshot |
| 62 | [PySceneDetect](https://github.com/Breakthrough/PySceneDetect/blob/main/scenedetect/detectors/content_detector.py) | Content detector for candidate boundaries |
| 63 | [TensorRT security guidance](https://docs.nvidia.com/deeplearning/tensorrt/11.5.0/reference/security.html) | Trusted engine and plugin provenance |
| 64 | [rust-av/nvidia-video-codec-rs](https://github.com/rust-av/nvidia-video-codec-rs) | Lower-level alternative for SDK bindings |

## 23. Which NVIDIA upscaler fits this archive?

_25 December 2026_

**Start with NVIDIA Video Super Resolution in the Linux VFX SDK. The RTX A6000 and 3080 Ti are both Ampere cards. The choice of SDK matters.**

NVIDIA calls its RTX Video Super Resolution model family [DLPP](https://catalog.ngc.nvidia.com/orgs/nvidia/multimedia/models/dlpp/-). Its model card describes a U-Net-based network that accepts a single RGB picture. This makes the method relevant to decoded video. The SDK supplies a usable integration path. A catalog entry alone does not establish that portable ONNX weights are available.

| Option | What it needs | Decision for the Z840 |
|---|---|---|
| [VFX SDK VSR](https://docs.nvidia.com/maxine/vfx/latest/Filters/VideoSuperResolution.html) | The [Linux installer](https://docs.nvidia.com/maxine/vfx/latest/LinuxVFXSDK/InstalltheVFXSDK.html) supplies the nvvfxvideosuperres feature separately from the core. Use packed RGBA or BGRA in CUDA memory. | First NVIDIA test if NGC access is available. Check the driver and feature load on each GPU. |
| [VSR NIM](https://docs.nvidia.com/nim/maxine/vsr/1.0.10/streaming/support-matrix) 1.0.10 | The compressed-video container requires Ada or newer. It has different requirements from the VFX SDK. | Skip on both Ampere cards. A newer driver cannot change the GPU generation. |
| [DLSS Super Resolution](https://github.com/NVIDIA-RTX/Streamline/blob/main/docs/ProgrammingGuideDLSS.md) | The rendering engine supplies per-pixel depth and motion vectors alongside color. A DVD rip lacks those scene buffers. | Skip for recorded TV. Codec block vectors and estimated optical flow do not recover the original rendering data. |
| [NVIDIA Image Scaling](https://github.com/NVIDIAGameWorks/NVIDIAImageScaling) and [VFX Upscale](https://docs.nvidia.com/maxine/vfx/latest/Filters/Upscale.html) | NIS provides MIT-licensed spatial scaling and sharpening shaders. VFX Upscale is a lightweight SDK effect. | Optional speed controls. Compare weak sharpening against Lanczos and watch for halos. |

### One extra benchmark for the existing worker

After field repair, compare the same 2× output from Lanczos, LiveActionV1 SPAN and VFX VSR Medium (2) and High (3). Use NVVFX_QUALITY_LEVEL. The default 0 selects bicubic. For clean footage, optionally test streaming mode 21 or 23. NVIDIA cautions against these modes on noisy or heavily blocked sources.

> **Count both conversions**
>
> Keep the input on the GPU. Convert NV12 to packed RGBA, run VSR, then pack the result for NVENC. Include both conversions in wall time. Only try a fused Rust kernel if the trace shows a meaningful cost. Benchmarking on the workstation remains open.


## 24. Can a video generator improve old TV?

_25 December 2026_

**Yes. Lightricks offers an upscaler that takes an existing video as its reference. It can invent convincing details, so use a short scene to check what changes.**

| Candidate | What it operates on | Where it belongs |
|---|---|---|
| [LTX-2.3 Pixel Spatial Upscaler](https://huggingface.co/Lightricks/LTX-2.3-22b-IC-LoRA-Pixel-Spatial-Upscaler) | A 2× or 4× IC-LoRA adapter for the 22B base model. The low-resolution clip guides a newly rendered video. | Try 2× on a favorite scene after cleanup. The authors describe creative detail synthesis. Inspect mouths, eyes and readable text. |
| [LTX-2.3 latent upscalers](https://huggingface.co/Lightricks/LTX-2.3) | The 1.5× and 2× spatial modules operate on the model’s internal video representation. The temporal 2× module adds frames. | For recorded input, measure the encoder and decoder alone before adding spatial scaling. Leave temporal scaling off to retain motion. |
| [HunyuanVideo 1.5](https://github.com/Tencent-Hunyuan/HunyuanVideo-1.5) SR | Tencent publishes 480-to-720 and 720-to-1080 stages. Its [SR pipeline](https://github.com/Tencent-Hunyuan/HunyuanVideo-1.5/blob/main/hyvideo/pipelines/hunyuan_video_sr_pipeline.py) consumes a low-resolution latent tensor. | Second research option. Evaluate a compatible video encoder and the cost of a round trip before testing the upscale. |

### A small test before processing an episode

- Choose a short continuous shot with speech, a camera move and a sign or logo. Keep one master, one conventionally resized reference and the best ordinary restoration from pages 6–7.

- Use the [Lightricks IC-LoRA example](https://github.com/Lightricks/ComfyUI-LTXVideo) with the 2× Pixel adapter in a separate worker. Start with a 48 GB A6000 if available. Check memory use first. At two bytes per parameter, 22 billion weights alone are about 41 GiB, before activations, the encoder or workspace.

- Hold the seed, input, output dimensions and timing fixed. Compare the reference setting with a lower adapter strength. Disable added frames and generated audio. Keep the source audio and verify the original start offset and running time.

> **Approve by fidelity**
>
> Reject changed lettering, altered identity, unstable textures or a changed timeline. Store any preferred creative version separately. The model card lists the LTX-2 Community License. Check the exact terms before product use. No model was run on the archive.

