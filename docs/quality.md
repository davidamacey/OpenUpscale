# Picture quality, measured

Instruments, not eyes. They can say how near a model comes to a picture that is known, and find some defects. They cannot say which picture you will like: that takes a [blind comparison](testing.md). Measured on 27 December 2026 with `scripts/quality.py`.

## Against a known good picture

An old video has no perfect original to compare with. So good pictures were made bad: three clips of 72 pictures from HD films (two live-action scenes with faces, one fast ride) were shrunk to 480 or 360 lines, once without loss ("clean") and once as an old rip with visible blocks (MPEG-4, quantizer 6). Each model enlarged them to 1080 lines again, and the result was compared with the HD picture.

Means of the three clips; higher is better in every column. "Clean" says how a model treats a good small picture, "rip" how it copes with damage.

| Model | Rip: PSNR | SSIM | VMAF | VMAF NEG | Clean: PSNR | SSIM | VMAF | VMAF NEG |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `lanczos` (plain resize) | 35.7 | 0.950 | 65 | 64 | 38.9 | 0.980 | 89 | 87 |
| `span` | 36.0 | 0.955 | 76 | 71 | 38.6 | 0.978 | 96 | 90 |
| `anime` | 34.5 | 0.950 | 75 | 67 | 36.2 | 0.967 | 90 | 81 |
| `general` | 32.3 | 0.942 | 83 | 61 | 33.2 | 0.959 | 95 | 72 |
| `x2plus` | 33.9 | 0.945 | 71 | 63 | 35.0 | 0.962 | 85 | 76 |
| `x4plus` | 33.3 | 0.944 | 75 | 65 | 34.1 | 0.958 | 89 | 77 |
| `seedvr2-3b` | 33.3 | 0.935 | 69 | 62 | 32.6 | 0.926 | 73 | 64 |
| `seedvr2-7b` | 33.9 | 0.943 | 72 | 65 | 34.5 | 0.950 | 76 | 70 |

One drawn clip from a DVD, shrunk to 240 lines and enlarged to 480, since no HD drawing was at hand. One clip only:

| Model | Rip: PSNR | SSIM | VMAF | VMAF NEG | Clean: PSNR | SSIM | VMAF | VMAF NEG |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `lanczos` (plain resize) | 34.9 | 0.941 | 72 | 70 | 37.9 | 0.977 | 88 | 86 |
| `span` | 34.7 | 0.952 | 84 | 78 | 35.9 | 0.970 | 99 | 89 |
| `anime` | 31.1 | 0.932 | 90 | 73 | 32.0 | 0.944 | 97 | 80 |
| `general` | 29.6 | 0.928 | 90 | 67 | 29.8 | 0.935 | 97 | 72 |
| `x2plus` | 32.2 | 0.937 | 82 | 72 | 33.2 | 0.953 | 92 | 80 |
| `x4plus` | 31.1 | 0.932 | 83 | 72 | 32.1 | 0.947 | 89 | 79 |
| `seedvr2-3b` | 31.3 | 0.921 | 72 | 61 | 31.1 | 0.919 | 74 | 62 |
| `seedvr2-7b` | 31.7 | 0.932 | 75 | 66 | 31.1 | 0.936 | 80 | 68 |

### What it shows

- On the rips `span` is the only one of these models that came nearer to the original than a plain resize in all four measures.
- On clean small pictures the plain resize is the nearest by PSNR and SSIM. A model adds something there, and what it adds is a guess.
- `general`, `x2plus`, `x4plus` and `anime` move further from the original than the plain resize does by PSNR, also where the picture looks sharper.
- On the drawn clip `span` is again the model that stays nearest. `anime` was made for drawings and draws the lines sharper, which VMAF likes and PSNR does not.
- SeedVR2 is among the furthest from it. It draws the picture again: in the clip that was looked at, the face was crisp, and not quite the same face.

### What each measure can and cannot say

| Measure | Says | Does not say |
| --- | --- | --- |
| PSNR | how far each point of the brightness is from the original, in dB | how it looks: a soft picture scores well, and sharp detail that is slightly out of place scores badly |
| SSIM | the same for local structure, up to 1 | the same limits, and differences in the third decimal can be plain to see |
| VMAF | a prediction of what viewers say about compressed video, 0 to 100 | whether detail is real. It was trained on compression and plain scaling, not on models, and it **rewards sharpening**: `general` gets 95 on the clean clips with the lowest PSNR but one |
| VMAF NEG | VMAF without the credit for sharpening | the rest of the above. Where VMAF is high and VMAF NEG low, the model sharpened |

They compare single pictures, so none of them sees flicker. Three clips are few: a difference of a point or two means nothing.

## The app's own measures

The [AI grade](testing.md#the-ai-grade) of a blind round is made from these. Here they were taken from the same rips, beside the plain resize. No blind round is in this table.

| Model | Blocks | ARNIQA | UVQ | Halo | Kept | Flicker |
| --- | --- | --- | --- | --- | --- | --- |
| `lanczos` (plain resize) | 1.72 | 0.20 | 3.38 | 0.001 | 1.00 | 0.0038 |
| `span` | 1.42 | 0.25 | 4.05 | 0.007 | 0.98 | 0.0043 |
| `anime` | 1.35 | 0.32 | 4.20 | 0.012 | 0.97 | 0.0042 |
| `general` | 1.34 | 0.41 | 4.29 | 0.030 | 0.96 | 0.0052 |
| `x2plus` | 1.27 | 0.32 | 4.10 | 0.012 | 0.97 | 0.0054 |
| `x4plus` | 1.28 | 0.40 | 4.27 | 0.018 | 0.96 | 0.0056 |
| `seedvr2-3b` | 1.24 | 0.37 | 4.20 | 0.029 | 0.93 | 0.0091 |
| `seedvr2-7b` | 1.28 | 0.36 | 4.21 | 0.023 | 0.95 | 0.0084 |

- **Blocks**: the 8-pixel grid of old compression; 1 is none. **ARNIQA** and **UVQ**: two learned scores of how good a picture looks, without knowing the original; higher is better.
- **Halo**: lines along edges that the source does not have. **Kept**: how much of the source is still recognised in the result, 1 is all. **Flicker**: change between pictures that the source does not have. For halo and flicker lower is better.
- The learned scores like a crisp picture, true or not. They put `general` and `x4plus` first, which the table above has far from the original. That is why the app shows halo, kept and flicker as warnings beside the grade.
- Their scales and limits come from three clips, and nobody has checked yet whether they agree with people. They pick out versions to look at. They do not choose a model.

## What the encoder loses

That is measured apart, against the model's own pictures: [encoding.md](encoding.md#the-three-words).

## Is the engine right?

A fast engine must give the pictures of the model it stands for. The first 8 pictures of every run are compared with the model in full precision; below 50 dB the next engine takes over ([testing.md](testing.md#on-the-gpu)). This says that the arithmetic is right, not that the model is good.

## Repeat it

```bash
MODEL_STORE_DIR=<model store> scripts/quality.py clip1.mkv clip2.mkv --engines lanczos,span,x2plus --gpu 0
```

Clips should be short, progressive, and have 1080 lines or more; `--lines 720` or `480` takes smaller ones. `--damage` sets how bad the rip is.
