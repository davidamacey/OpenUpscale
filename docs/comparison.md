# OpenUpscale, video2x and trtvideo on the same clip

Measured on the evening of 27 December 2026 with version 0.1.0, on one RTX A6000 (card 0). Repeat with:

```bash
scripts/tool_comparison/compare.py <progressive SD clip> --models <model store> --gpu 0 --runs 3
```

It writes `report.json` and same-frame crops to `results/compare/` (not in git). The tools are
[video2x](https://github.com/k4yt3x/video2x) 6.4.0 (ncnn, Vulkan) and
[trtvideo](https://github.com/egor-fedorov/trtvideo) 0.7.0 (TensorRT; 0.8.0 was not published), both as their published
images, without network. Clip: 640x480 live action, 29.97 fps, the same one as in the morning's first measurement.

## Speed

Pictures per second of the whole run, `docker run` to its end: the middle of three runs, with the range. Output at the model's own size.

| Model | Size | Pictures | OpenUpscale | trtvideo (FP16) | video2x |
| --- | --- | --- | --- | --- | --- |
| `span` | 2x | 300 | **31.6** (31.6 to 32.6) | **48.5** (38.6 to 51.4) | no such model |
| `anime` | 4x | 200 | **19.6** (18.6 to 20.0) | **34.0** (29.5 to 34.6) | **8.2** (7.3 to 8.4) |
| `general` | 4x | 200 | **15.7** (15.5 to 16.0) | **29.8** (29.2 to 30.1) | no such model |
| `x2plus` | 2x | 200 | **6.9** (6.8 to 6.9) | **10.7** (10.6 to 10.8) | no such model |
| `x4plus` | 4x | 60 | **1.09** (1.09 to 1.10) | **2.94** (2.93 to 2.96) | **0.88** (0.87 to 0.90) |

These clips last 2 to 10 seconds, so start-up weighs far more than in an episode. The speed of a long video is in [models.md](models.md#speed-and-size).

In the morning, before the faster start-up and the TensorRT parts of `x2plus` and `x4plus`, OpenUpscale made 16.0, 11.4, 11.0, 4.9 and 0.80 in the order of the table. The machine was
busier then (load 43 to 98, now 15 to 44), and trtvideo, unchanged, also gained 27 to 50% from that. So our figures rose by 36 to 98%, but only part of that is our doing; for `general` none of it.

## Where the time goes

`span`, 300 pictures, two runs each, seconds:

| Part | OpenUpscale | trtvideo |
| --- | --- | --- |
| container and Python, doing nothing | 2.7 | 2.6 |
| whole run | 9.1 | 6.1 |
| the loop: decode, model, encode | 144 pictures a second | 148 pictures a second |

- **Start-up, and a second to finish, is nearly the whole difference for `span`.** With 787 pictures it is still 3 s (12.5 against 9.3), and the loops run at 143 and 151 pictures a second. From the
  start of Python to our first picture 3.4 s pass (5.1 for `x2plus`, 7.6 for `x4plus`): PyTorch, the model, and the check of the first 8 pictures against full precision,
  which trtvideo does not do.
- **The encoder's preset** matters only for the fast 4x models at their own size. With trtvideo's preset p4 in place of our p6, `anime` at 2560x1920 went from 64 to 94 pictures a second in
  the loop, 1.2 s of 10; trtvideo's loop made 129. `span` stayed the same.
- **Decoding on the card** (`OPENUPSCALE_DECODE=card`) saved nothing: 0.5 to 1.7 s more a run for its own check, and the same loop.
- **Precision** decides for the heavy models. Ours are partly or wholly in FP32, because no faster form passed the picture check:

| Loop, pictures a second | OpenUpscale | trtvideo FP16 | trtvideo's engine built in FP32 |
| --- | --- | --- | --- |
| `span` | 144 (FP16) | 148 | 68 |
| `anime` | 64 (p6), 94 (p4) (2 stages in FP32) | 129 | 53 |
| `x2plus` | 10.8 (4 stages in FP32) | 15.7 | 6.7 |

`general` and `x4plus` were not taken apart. `x4plus` runs in FP32 here and in FP16 there, and takes 2.7 times as long.

## Picture

The reference is the same weights in PyTorch FP32, through OpenUpscale's own decoding and colour, written lossless.
PSNR in dB (higher is closer) and SSIM, in RGB, over every picture.

**Finished files** (what you would keep):

| Model | OpenUpscale | trtvideo | video2x |
| --- | --- | --- | --- |
| `span` | 43.7 / 0.980 | 42.4 / 0.977 | - |
| `anime` | 45.2 / 0.981 | 43.5 / 0.978 | 38.5 / 0.963 |
| `general` | 45.8 / 0.984 | 43.6 / 0.979 | - |
| `x2plus` | 43.3 / 0.978 | 42.1 / 0.974 | - |
| `x4plus` | 43.6 / 0.975 | 40.4 / 0.966 | 32.4 / 0.916 |

Lossless, so without the encoder: OpenUpscale 58.6 to 62.6, and 90.6 with `x4plus`; video2x 38.6 (`anime`) and 32.3 (`x4plus`), so its gap is
not the encoder.

**The model itself**, worst picture in PSNR and largest difference of 255. Our limit is 50 dB and 3.
OpenUpscale: every picture; trtvideo's engines: every 20th, run in its own image on the same input.

| Model | OpenUpscale (what ran) | trtvideo FP16 | Same export, FP32 |
| --- | --- | --- | --- |
| `span` | 69.7, 2 (TensorRT FP16) | 69.7, 1: pass | 80.4, 1 |
| `anime` | 75.3, 2 (TensorRT, part FP32) | 71.4, 4: fail | 73.4, 4: fail |
| `general` | 79.6, 1 (TensorRT FP32, then PyTorch FP16) | 67.4, 5: fail | 72.8, 5: fail |
| `x2plus` | 76.0, 1 (TensorRT FP32, then PyTorch FP16) | 62.0, 5: fail | 134, 1 |
| `x4plus` | 133, 1 (TensorRT FP32) | 59.8, 11: fail | 134, 1 |

The FP32 engine for `anime` was right in the morning (148 dB, 1) and off this time, from the same export: two builds of one model can differ. That is why every run checks
its engine here.

## Findings

### Where we lose

- trtvideo is faster on every model: 1.5 to 1.9 times on these short clips, 2.7 times with `x4plus`. For `span` nearly all of it is start-up, and about 5% is left in
  the loop over an episode. For `x2plus` and `x4plus` it stays, as the price of the picture check.
- video2x is slower than both, and close to us only with `x4plus`.

### Where we win

- Closer finished files on every model measured (1.2 to 3.2 dB over trtvideo, 6.7 to 11.2 dB over video2x).
- 2.4 times the speed of video2x with `anime`, 1.2 times with `x4plus`.
- video2x lost 2 pictures of 200 (`anime`) and 2 of 60 (`x4plus`) in every run. In the morning one `anime` run also ended with `double free or
  corruption`, and from the AVI original it wrote 29 of 30.
- 1080p in one pass. The others write 2x or 4x only and need a second encode (2 s for these clips). Whole job in seconds: `span` 10.0 against
  6.2 + 2.0, `anime` 10.0 against 5.9 + 2.0 (video2x 24.1 + 2.3), `general` 12.3 against 6.7 + 2.1, `x2plus` 29.3 against 18.7 + 1.6.
- An engine that drifts is refused and the next one used; neither tool checks.

In the morning's crops no tool showed a broken picture; video2x's colours differ slightly from the reference.

## What makes this not quite fair

- **The server was shared**: load 15 to 44 on 48 threads. Card 0 did no other work before a run, but other services held 2.9 to 9.3 GB of its memory. One clip, short lengths.
- **Input**: all got one H.264 copy at `-qp 1`, not the AVI. trtvideo names only H.264 and HEVC. A first try with
  lossless H.264 gave it broken blocks (NVDEC does not take that profile); those figures are not used.
- **Decoding**: trtvideo on the card; the other two on the CPU.
- **Encoder**: all HEVC NVENC on the same card. Ours and video2x: preset p6, VBR, CQ 20. trtvideo offers only a
  bitrate: preset p4, CBR, set to ours; its files came out 6 to 12% smaller, which costs it some PSNR.
- **Colour**: ours converts to BT.709; the others keep BT.601. Each file was read with the matrix it declares.
- **Weights**: the same releases. video2x ships its own ncnn conversion and tiles the picture.
- **Engines**: all built before timing. trtvideo validates `x2plus` and SPAN; its `anime`, `general` and `x4plus`
  engines go beyond that.
- NVIDIA VSR is left out: neither other tool has it.
