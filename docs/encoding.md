# How the finished file is encoded

Every upscaled video is encoded once, by the graphics card, straight from the pictures the model made. This page says which settings, why, and what each codec costs. Measured on 27 December 2026.

## In short

- **HEVC on the card (NVENC) is the default.** Balanced now gives files of 40% of the size before, at an average VMAF of 95.1 (before: 97.8).
- A whole episode (23 min 45 s, 512x384 to 1080p with `span`) went from 1254 MB to about 530 MB (510 MB of picture and 21 MB of sound).
- The gain is the quality number. Every other setting of the encoder that we tried gave the same or worse for its size.
- **10-bit** (`--bits 10`) costs no size and removes most of the banding. Choose it where every player is from about 2017 or later.

## The three words

Each word aims at the same quality in every codec: the average [VMAF](https://github.com/Netflix/vmaf) against the model's own pictures, kept without loss. The table is in `runner/encode.py`.

| Word | Aim | HEVC NVENC | Size of before | VMAF, mean | Worst clip | Worst 1% of pictures |
| --- | --- | --- | --- | --- | --- | --- |
| Before (balanced) | none was set | `cq 20` | 100% | 97.8 | 96.4 | 95.3 |
| Best | 97 | `cq 23` | 69% | 97.1 | 95.7 | 94.2 |
| **Balanced** | **95** | `cq 27` | **40%** | 95.1 | 93.9 | 88.5 |
| Smaller | 92 | `cq 31` | 23% | 91.8 | 88.6 | 78.8 |

The bar for Balanced is 95, the [default of ab-av1](https://github.com/alexheretic/ab-av1/blob/main/src/command/crf_search.rs), a tool that searches for the smallest file at a given quality. In side-by-side stills of two clips, Balanced could not be told from the lossless picture. That is one look at stills, not a blind test. The 88.5 is from one clip with fast motion and hard cuts (a 352x240 show, 352x240); in the other seven the worst 1% is at 92.1 or better.

## Codecs

At Balanced quality, on 1440x1080, four clips. Speed is of the encoder alone on a busy machine; the models make 1 to 105 pictures a second, so on the card the encoder is not what you wait for.

| Codec | Encoder, number | Size of before | VMAF | Pictures a second |
| --- | --- | --- | --- | --- |
| **`hevc`** | NVENC `cq 27` | 41% | 95.5 | 112 |
| `hevc`, 10-bit | NVENC `cq 27` | 41% | 95.8 | 98 |
| `h264` | NVENC `cq 26` | 53% | 95.9 | 112 |
| `av1` | NVENC `cq 33` | not measured | not measured | not measured |
| `av1-cpu` | SVT-AV1 preset 6 `crf 25` | 39% | 95.8 | 29 |
| `av1-cpu`, 10-bit | SVT-AV1 preset 6 `crf 25` | 39% | 96.1 | 19 |
| no card: `hevc` | x265 medium `crf 20` | 45% | 95.6 | 15 |
| no card: `h264` | x264 medium `crf 19` | 65% | 95.8 | 45 |
| not offered: VP9 | libvpx `crf 30`, speed 3 | 38% | 95.0 | 9 |

NVENC's speed here includes reading the raw pictures from disk. NVIDIA gives [171 pictures a second at `p7` and 335 at `p5`](https://docs.nvidia.com/video-technologies/video-codec-sdk/13.0/nvenc-application-note/index.html) for 1080p on this generation.

- **AV1 on the card** needs an RTX 40 (Ada) or newer. NVIDIA's [support matrix](https://developer.nvidia.com/video-encode-decode-support-matrix) lists none for the RTX A6000 and the RTX 3080 Ti, and trying it here fails. **It is built but was never run on a card that has it**: only the choice, the detection and the fallback are tested. Its quality numbers are HEVC's, stretched to AV1's scale; measure them on the first such card.
- **Without it**, `--codec av1` writes HEVC on the card and says so, on the command line. The web app refuses the codec, with the reason, when none of its cards has it; if only some have it, a job on another card writes HEVC and says so in its note. Settings shows what each card encodes.
- **AV1 on the processor** (`--codec av1-cpu`, SVT-AV1) is a choice for those who want the smallest file and can wait. The gain is small: by VMAF about 8% at Balanced and 17% at Smaller, at a quarter of the speed, which then holds back the fast models.
- **VP9 is not worth offering.** NVIDIA's cards decode it but do not encode it, and libvpx ran at a third of SVT-AV1's speed for no smaller a file. Whatever plays VP9 and not HEVC also plays H.264.
- x265 and x264 run only where no card can encode, or with `OPENUPSCALE_ENCODER=x265`.

## What was tried on NVENC and left out

At `cq 28`, eight clips. A change is worth having only if it lies above the line that `cq` alone draws: about 0.7 VMAF for each 12% of size.

| Change | Size of before | VMAF | Speed |
| --- | --- | --- | --- |
| none (`p6`, `vbr`) | 35% | 94.5 | 105 |
| [lookahead](https://docs.nvidia.com/video-technologies/video-codec-sdk/13.0/nvenc-video-encoder-api-prog-guide/index.html) 32 | 36% | 94.5 | 89 |
| `p7`, two full passes, 4 B-frames with a middle reference, lookahead | 37% | 94.5 | 77 |
| spatial AQ | 39% | 94.1 | 105 |
| UHQ tuning (`p7`) | 40% | 94.8 | 57 |
| `p4` | 35% | 94.4 | 158 |
| 10-bit | 35% | 94.8 | 99 |
| plain at `cq 27`, to compare | 40% | 95.1 | 112 |

- The guide recommends lookahead, B-frame references and adaptive quantization for recording. `p6` with the `hq` tuning already uses B-frames, and upscaled SD video is smooth, so there is little left for them to find.
- The guide also says to turn AQ off when measuring by PSNR, since it moves bits to flat areas for the eye. VMAF is hard on it too, while SSIM likes it a little better. It was left out for want of a clear gain, not because it is proven worse. Temporal AQ was tried on one clip only: 0.4 lower at the same size.
- UHQ works on these cards. It includes a filter over time that takes away noise, which here means detail of the model's picture, and it halves the speed.
- **Split-frame encoding** shares each picture between the encoders of a card that has several (some RTX 40 and 50 models). NVIDIA says it "improves the encoding speed" and "degrades quality", so it is asked for only from 2112 lines on, where one encoder can be slower than the model. Cards with one encoder ignore it, as tested here; the gain on others is not measured.

## 10-bit

Banding is measured with CAMBI, part of VMAF: 0 is none, and from about 5 it annoys. 8-bit files have 3.1 on average, 10-bit files 0.6, at the same size. The default stays 8-bit because HEVC players from before about 2017 often lack 10-bit.

## Grain

`--clean grain` ([Cleaning up](usage.md#cleaning-up)) is added to the finished picture on the card, before this one encoding, so it works with every codec, quality and depth. Fine grain is the first thing an encoder throws away. 48 pictures of a black and white sitcom at 1620x1080, HEVC NVENC:

| Grain | Kept at `cq 31` / `cq 27` / `cq 23` | Size at `cq 27` |
| --- | --- | --- |
| as fine as a pixel, spread 3 | 2% / 5% / 11% | x1.24 |
| **two pixels wide, spread 4** | 32% / 49% / 59% | x1.82 |

So the grain is about two pixels wide (`runner/grain.py`). A 20 s clip of the same show went from 12.5 to 18.2 MB at Balanced and from 7.7 to 10.6 MB at Smaller, at the same speed (span, RTX 3080 Ti). Best keeps the most of it. The other three clean-up filters run before the model and change nothing here.

## Shrinking a file that is already there

Not offered. Encoding the old `cq 20` file again at `cq 28` gave 1.2 to 1.3 VMAF less than encoding the model's pictures at `cq 28` directly: the second encoder also spends bits on the damage of the first. With the fast models, upscaling again takes about as long as the first time, with no loss. If the source is gone:

```bash
ffmpeg -i old.mkv -map 0 -c copy -c:v hevc_nvenc -preset p6 -rc vbr -cq 27 -b:v 0 new.mkv
```

## How it was measured

- Eight clips of 6 s from seven shows (one of them twice), upscaled to 1080p with `span` (the cartoon with `anime`) and kept in FFV1. Codecs on the processor: four of them (three live action, one cartoon).
- VMAF v0.6.1 through FFmpeg's libvmaf. The first runs scored every picture, the others every third. NVENC of an RTX 3080 Ti, FFmpeg 9.1.
- VMAF says how near a file is to the model's picture, not whether that picture is good. Two numbers of different codecs that match by VMAF may still look different.
- Sizes are the picture only. The short clips have one full picture each, much as in the finished file.
- [HandBrake](https://handbrake.fr/docs/en/latest/workflow/adjust-quality.html) works the same way, with one constant quality number per encoder (RF 20 to 24 for 1080p with x265). [Av1an](https://rust-av.github.io/Av1an/Features/TargetQuality.html) and ab-av1 search the number for each scene or file by encoding samples first. That would need the upscaled pictures twice, and is a possible next step for sources that differ as much as a 352x240 show.
