# OpenUpscale, video2x and trtvideo on the same clip

Measured 27 December 2026 on one RTX A6000 (card 0). Repeat with:

```bash
scripts/tool_comparison/compare.py <progressive SD clip> --models <model store> --gpu 0
```

It writes `report.json` and same-frame crops to `results/compare/` (not in git). The tools are
[video2x](https://github.com/k4yt3x/video2x) 6.4.0 (ncnn, Vulkan) and
[trtvideo](https://github.com/egor-fedorov/trtvideo) 0.7.0 (TensorRT; 0.8.0 was not published), both as their published
images, without network. Clip: 640x480 live action, 29.97 fps.

**Since then**, on the same day: `x2plus` and `x4plus` became faster and every run starts sooner
([plan, section 18](design/gpu_pipeline_plan.md)). The tables below are from before; trtvideo was not timed again.

## Speed

Pictures per second of the whole run, `docker run` to its end; both runs given. Output at the model's own size.

| Model | Size | Pictures | OpenUpscale | trtvideo (FP16) | video2x |
| --- | --- | --- | --- | --- | --- |
| `span` | 2x | 300 | 15.6, 16.5 | 34.7, 29.8 | no such model |
| `anime` | 4x | 200 | 10.2, 12.7 | 22.0, 24.1 | 6.5 (other run crashed) |
| `x2plus` | 2x | 200 | 4.7, 5.1 | 7.9, 8.9 | no such model |
| `general` | 4x | 200 | 12.4, 9.6 | 25.0, 15.9 | no such model |
| `x4plus` | 4x | 60 | 0.78, 0.82 | 2.3, 1.9 | 0.78, 0.72 |

## Picture

The reference is the same weights in PyTorch FP32, through OpenUpscale's own decoding and colour, written lossless.
PSNR in dB (higher is closer) and SSIM, in RGB, over every picture.

**Finished files** (what you would keep):

| Model | OpenUpscale | trtvideo | video2x |
| --- | --- | --- | --- |
| `span` | 43.7 / 0.980 | 42.4 / 0.977 | - |
| `anime` | 45.2 / 0.981 | 43.5 / 0.978 | 38.5 / 0.963 |
| `x2plus` | 43.3 / 0.978 | 42.1 / 0.974 | - |
| `general` | 45.8 / 0.984 | 43.6 / 0.979 | - |
| `x4plus` | 43.6 / 0.975 | 40.4 / 0.966 | 32.4 / 0.916 |

Lossless, so without the encoder: OpenUpscale 58.4 to 62.6 (`x4plus` is the reference itself); video2x 38.6
(`anime`) and 32.3 (`x4plus`), so its gap is not the encoder.

**The model itself**, worst picture in PSNR and largest difference of 255. Our limit is 50 dB and 3.
OpenUpscale: every picture; trtvideo's engines: every 20th, run in its own image on the same input.

| Model | OpenUpscale (what ran) | trtvideo FP16 | Same export, FP32 |
| --- | --- | --- | --- |
| `span` | 69.5, 2 (TensorRT FP16) | 69.7, 1: pass | 80.4, 1 |
| `anime` | 75.3, 2 (TensorRT, part FP32) | 71.6, 4: fail | 148, 1 |
| `x2plus` | 76.0, 1 (PyTorch, part FP32) | 61.5, 5: fail | 134, 1 |
| `general` | 79.6, 1 (TensorRT FP32, then PyTorch FP16) | 67.6, 5: fail | 72.8, 5: fail |
| `x4plus` | the reference (PyTorch FP32) | 59.8, 16: fail | 134, 1 |

## Findings

### Where we lose

- **Start-up.** 6 to 10 s pass before our first picture (PyTorch, model load, the check of the first 8 pictures
  against FP32); the parts were not timed separately. `span` runs at about 100 fps once going and still manages only
  16 over 300 pictures. This dominates short clips and previews, much less a whole episode.
- **`x2plus`.** trtvideo's TensorRT FP16 engine is about 1.7 times faster end to end. Ours runs it in PyTorch because
  our TensorRT engines were off. Theirs is over our limit too (5 of 255), but at 61.5 dB it is far better than our
  earlier probe of 33.7 dB ([survey](research/pipeline_landscape.md), section 2). Their export is worth a try here.
- **`x4plus`.** About 2.5 times slower than trtvideo: we run it in FP32 because no faster form passed. Their FP16
  engine is off by up to 16 of 255 (3 pictures checked).
- **`anime` and `general`.** About half of trtvideo's rate on 200 pictures, a good part of it start-up (6 to 8 s of
  16 to 21).

### Where we win

- Closer finished files on every model measured (1.2 to 3.2 dB over trtvideo, 6.7 to 11.2 dB over video2x).
- video2x lost 2 pictures of 200 (`anime`) and 2 of 60 (`x4plus`), one `anime` run ended with `double free or
  corruption`, and from the AVI original it wrote 29 of 30.
- 1080p in one pass. The others write 2x or 4x only and need a second encode (2 to 3 s for these clips). We are
  still slower for it: `span` 19 s against 9 + 3, `anime` 17 against 9 + 2 (video2x 30 + 3), `x2plus` 44 against
  24 + 2.
- An engine that drifts is refused and the next one used; neither tool checks.

In the crops no tool shows a broken picture; video2x's colours differ slightly from the reference.

## What makes this not quite fair

- **The server was busy**: load 43 to 98 (other work on the CPU). Card 0 was idle apart from 2.9 GB held by another
  service. Read the speeds as ratios on a loaded machine, not as best figures. Two runs, one clip, short lengths.
- **Input**: all got one H.264 copy at `-qp 1`, not the AVI. trtvideo names only H.264 and HEVC. A first try with
  lossless H.264 gave it broken blocks (NVDEC does not take that profile); those figures are not used.
- **Decoding**: trtvideo on the card; the other two on the CPU.
- **Encoder**: all HEVC NVENC on the same card. Ours and video2x: preset p6, VBR, CQ 20. trtvideo offers only a
  bitrate: preset p4, CBR, set to ours; its files came out 5 to 12% smaller, which costs it some PSNR.
- **Colour**: ours converts to BT.709; the others keep BT.601. Each file was read with the matrix it declares.
- **Weights**: the same releases. video2x ships its own ncnn conversion and tiles the picture.
- **Engines**: all built before timing. trtvideo validates `x2plus` and SPAN; its `anime`, `general` and `x4plus`
  engines go beyond that.
- NVIDIA VSR is left out: neither other tool has it.
