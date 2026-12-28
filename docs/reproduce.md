# Reproduce the measurements

Every figure in these documents came from a script in this repository. This page says how to run each one on your own videos, what it writes and what the result means.
Expect other numbers than ours: they depend on the clips and the card. What should come back is the order of things, and the checks should pass.

| Question | Tool | Our results |
| --- | --- | --- |
| Which model do **you** like best? | [blind rounds](#blind-rounds) | none: only you can say |
| How near does a model come to a known good picture? | [`scripts/quality.py`](#degrade-and-restore) | [quality](quality.md) |
| The same, with a real SD and HD release | [by hand](#a-real-sd-and-hd-pair), there is no script | none |
| How big are the files, and what does the encoder lose? | [`scripts/codec_quality.py`](#codecs) | [encoding](encoding.md#every-codec-and-word) |
| Does every model, codec and option make a sound file? | [`scripts/media_matrix.py`](#every-option-each-file-checked) | [what was checked](models.md#what-was-checked) |
| How fast is it, and is the fast engine right? | [`scripts/bench.py`](#speed) | [speed](models.md#speed-and-size) |
| How does it compare with other programs? | [`scripts/tool_comparison/compare.py`](#other-tools) | [comparison](comparison.md) |
| How were my videos stored? | [`info`, the motion tests](#motion-detection) | [testing](testing.md#without-a-gpu) |
| What is in my library? | [`scripts/inventory.py`](#inventory) | [sources](sources.md) |

## Before you start

- An [installed](usage.md#install) OpenUpscale; `./openupscale.sh doctor` should end in `Ready`. The commands are run in its folder.
- Python 3.11 or newer on the machine itself. The scripts need no packages; only the [motion tests](#motion-detection) do.
- For `quality.py` and `codec_quality.py`, an `ffmpeg` with **libvmaf**. The one of Ubuntu and Debian has none, and the scripts say so before they begin. Check with
  `ffmpeg -v error -filters | grep libvmaf`. A [static build](https://github.com/BtbN/FFmpeg-Builds/releases) (`linux64-gpl`) has it: unpack it and put its `bin` folder first,
  `export PATH=/path/to/ffmpeg/bin:$PATH`.
- A quiet card for anything about speed: look at `nvidia-smi`. `--gpu N` chooses the card.
- Time: on a busy server, with these clips, `quality.py` with five models took 9 minutes and `codec_quality.py` 15, most of it on the processor.
- Everything is written below `results/`, which git ignores. NVIDIA's licence keeps benchmark results of its `vsr` and `vsr-ultra` private: leave those two out of what you publish.

### Clips

Two short clips are enough to try all of it. From your own videos, 300 seconds in:

```bash
mkdir -p results/clips
ffmpeg -ss 300 -i "/path/to/good film.mkv" -t 5 -map 0:v:0 -c:v ffv1 -pix_fmt yuv420p results/clips/good.mkv
ffmpeg -ss 300 -i "/path/to/old episode.avi" -t 20 -map 0:v:0 -map "0:a:0?" -c copy results/clips/old.avi
```

`good.mkv` is what the models are to come back to: at least 1080 lines, progressive, sharp, SDR, little grain, not itself an upscale. `old.avi` is an ordinary SD video. Take several
of each, of different kinds; one clip says something about that clip.

To see only whether the scripts work, generate them. The pictures are of no use for judging a model:

```bash
mkdir -p results/clips
ffmpeg -f lavfi -i "mandelbrot=size=1920x1080:rate=24" -t 3 -c:v ffv1 -pix_fmt yuv420p results/clips/good.mkv
ffmpeg -f lavfi -i "mandelbrot=size=640x480:rate=24" -f lavfi -i "sine=frequency=300" -t 13 \
    -c:v mpeg4 -q:v 5 -c:a libmp3lame results/clips/old.avi
```

## Degrade and restore

An old video has no perfect original to compare with. So a good picture is made small and bad, each model enlarges it, and the result is compared with the good picture.

```bash
scripts/fetch_models.sh grading    # once, 270 MB, for the grader
scripts/quality.py results/clips/good.mkv --engines span,anime,general,x2plus --gpu 0
```

The last part, the app's own grader, needs the web app's worker image (`./setup-openupscale.sh --web`). `--no-grader` leaves it out.

**What it does,** for each clip:

1. The clip is resized (bicubic) to `--lines` (1080, or 720 or 480), in BT.709, and kept without loss. This is the reference.
2. The reference is shrunk (bicubic) to 480 lines for 1080, 360 for 720 or 240 for 480; widescreen to three quarters of that, as SD has it. The colours become BT.601. Kept without loss,
   this is **clean**.
3. The clean one is encoded as MPEG-4 at quantizer 6 (`--damage`, 2 to 31, higher is worse) with a key picture every 250. This is **rip**: it has blocks and ringing.
4. Every engine enlarges both to the size of the reference, through `openupscale.sh` as you would, but in 10-bit HEVC at quality number 10, so that the encoder hides no difference.
   `lanczos`, a plain resize, always runs too.
5. Each picture is compared with the reference picture of the same number: PSNR, SSIM, VMAF (`vmaf_v0.6.1`) and VMAF NEG. **Only the brightness is scored.** The colours are stored at half
   the size in all these files, and a model that shifts them is not found here.
6. The grader measures the same files beside the plain resize ([what its columns mean](quality.md#the-apps-own-measures)).

**What it writes:** a table of means on the screen, and one row per clip, source and engine in `results/quality/rows-1080.json`. There, `vmaf_low` is the picture that one in a hundred is
worse than. The videos stay in `results/quality/<clip>/`: look at them.

**How to read it:** compare a model with `lanczos` in the same table, never with a number from elsewhere. A model that is lower in PSNR and SSIM but higher in VMAF has mostly sharpened;
VMAF NEG gives less credit for that. [What each measure can and cannot say](quality.md#what-each-measure-can-and-cannot-say).

**Limits:** real old video has more wrong with it: tape noise, colour bleeding, interlacing, several encodings on top of each other, and a camera and lens of its time. A model that was
trained on damage made in this way has an advantage. Nothing here sees flicker, except the grader, and nothing knows what you like.

## A real SD and HD pair

The harder test is a programme that you own both as an old SD release and as a later HD one. **There is no script for it**, because the two seldom match by themselves: the HD release often has
another crop, other colours, another cut or less grain. We have not done it. By hand:

1. Take the same shot from both, without a cut in it, a few seconds long. Telecined or interlaced SD comes back to its film pictures by itself when it is upscaled; `./openupscale.sh info`
   says what was found. Both must then have the same number of pictures a second.

   ```bash
   mkdir -p results/pair
   ffmpeg -ss 300 -i "/path/to/sd.mkv" -t 6 -map 0:v:0 -c:v ffv1 results/pair/sd.mkv
   ffmpeg -ss 301.5 -i "/path/to/hd.mkv" -t 6 -map 0:v:0 -c:v ffv1 results/pair/hd.mkv
   ```

2. Upscale the SD one with each model, and with `lanczos` as the control:

   ```bash
   for model in lanczos span; do
       ./openupscale.sh upscale results/pair/sd.mkv -o "results/pair/$model" --model "$model" --quality 10 --bits 10
   done
   ```

3. Bring the HD one to the same picture area and size. Compare two stills and set `crop` (width:height:left:top) until the same things are at the edges; 1440x1080 is for 4:3:

   ```bash
   ffmpeg -i results/pair/hd.mkv -vf "crop=1440:1080:240:0,scale=1440:1080,setsar=1,format=yuv420p" \
       -c:v ffv1 results/pair/reference.mkv
   ```

4. Find the shift in time. The highest number wins; 5 means none, 6 that the HD clip begins one picture early:

   ```bash
   for n in 0 1 2 3 4 5 6 7 8 9 10; do
       printf '%s ' "$n"
       ffmpeg -nostdin -hide_banner -i results/pair/lanczos/sd.1080p.mkv -i results/pair/reference.mkv -lavfi \
           "[0:v]trim=start_frame=5,setpts=N/25/TB,format=yuv420p[a];[1:v]trim=start_frame=$n,setpts=N/25/TB[b];[a][b]psnr=shortest=1" \
           -f null - 2>&1 | sed -n 's/.*PSNR y:\([0-9.inf]*\).*/\1/p'
   done
   ```

   If no number stands out, the crop is wrong or the pictures differ too much. Then stop here: the scores would measure that.

5. Score each model with the shift that was found, here 5:

   ```bash
   shift=5
   for model in lanczos span; do
       echo "$model"
       ffmpeg -nostdin -hide_banner -i "results/pair/$model/sd.1080p.mkv" -i results/pair/reference.mkv -lavfi \
           "[0:v]trim=start_frame=5,setpts=N/25/TB,format=yuv420p,split=3[a][b][c];[1:v]trim=start_frame=$shift,setpts=N/25/TB,split=3[d][e][f];[a][d]psnr=shortest=1;[b][e]ssim=shortest=1;[c][f]libvmaf=model=version=vmaf_v0.6.1neg:shortest=1" \
           -f null - 2>&1 | grep -oE 'PSNR y:[0-9.]+|SSIM Y:[0-9.]+|VMAF score: [0-9.]+'
   done
   ```

Read only the differences between the models. All of them will score far lower than in the test above, since the two releases differ in colour and grain whatever a model does. A blind look at the
upscale beside the HD release says more.

## Codecs

```bash
scripts/codec_quality.py results/clips/old.avi --engine span --gpu 0
```

The model's pictures are kept once with next to no loss. Then each codec, bit depth and quality word makes the file again, and that is compared with the kept one. So the scores say what the
**encoder** lost, and nothing about the model. That is 21 files a clip. It prints a table with megabytes an hour, VMAF, the worst hundredth, PSNR, SSIM and pictures a second, and writes
`results/codecs/rows.json`.

Speeds of `av1-cpu` and `x265` are those of your processor. AV1 on the card (`av1`) is not in the list: on a card that has it, an RTX 40 or newer, add `("av1", 8, "auto")` to `WAYS` in the
script. We would like to see that table.

## Every option, each file checked

```bash
scripts/media_matrix.py results/clips/old.avi --gpu 0                          # everything, about 50 files
scripts/media_matrix.py results/clips/old.avi --groups engines --engines lanczos,span --gpu 0    # a part
scripts/media_matrix.py results/clips/old.avi --groups sources --also dvd.vob camera.mts --gpu 0    # other kinds of source
```

It asks whether the file is right, not whether it is pretty. Each result is decoded to its end, its pictures are counted against the source's, and size, shape, colour tags, start, length,
tracks, languages and chapters are compared. Every picture must also resemble a plain resize of the same moment, so that a black, torn or misplaced one is found. A line begins with `ok` or
`FAIL` with the reason, and any failure makes the script end with an error. A still of each file and the rows go to `results/matrix/`. The clip should have fewer than 720 lines.

## Speed

```bash
scripts/bench.py results/clips/old.avi --engines span,anime --runs 3 --gpu 0
```

Each engine runs three times from start to finish, as a user would run it. The first line of each gives the pictures a second of the **whole run**, start-up included, and of the **loop** alone.
On a short clip start-up weighs most; the loop is what a long video gets. Before each run it waits up to 5 minutes (`--wait`) for a quiet machine. A run made while it was busy does not count, or is marked
`*` when there is no other. Busy means other work on the card, or a load over 48 (`--max-load`): on most machines set that to the number of processor threads.

One more run then compares every picture with the model in full precision: `pass` means at least 50 dB and no value further off than 3 of 255. The first use of a model builds its engine, which
makes that run minutes longer: run `./openupscale.sh preview` with the model once before, or give more runs. Rows go to `results/bench/`.

Give a clip of a minute or more for figures worth quoting, progressive, or with `--motion auto`.

## Other tools

```bash
scripts/tool_comparison/compare.py results/clips/old.avi --models weights --only span --runs 3 --gpu 0
```

`--models` is the folder of the weights: `weights`, or `MODEL_STORE_DIR` in `.env`. The clip must be progressive SD, with at least 300 pictures. The published images of video2x and trtvideo are
downloaded on first use (up to 15 GB, 28 GB on disk), and an engine of trtvideo is built for the size of the clip. All tools get the same copy of the clip, the same weights and the same card, one after the other
in turn. Speeds are printed; `results/compare/report.json` has everything, with PSNR and SSIM in RGB against the same model in full precision, and `crops/` has the same detail from each tool.
Method, and what is not quite fair: [comparison](comparison.md#what-makes-this-not-quite-fair).

## Motion detection

```bash
./openupscale.sh info results/clips/old.avi
```

The line `motion` says how the pictures were stored: `progressive`, `ivtc` (film spread over 30 pictures a second), `match` (shifted fields) or `bob` (true interlacing). To check it, step
through a preview: no comb lines, no jerks, and no picture twice in a row.

That detection is right on clips whose nature is known is tested without a graphics card, on all 48 kinds of generated lossy clips:

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest -q -m motion_grid tests/test_motion.py
```

To make a telecined clip yourself, which must come out as `ivtc`:

```bash
ffmpeg -f lavfi -i "mandelbrot=size=720x480:rate=24000/1001" -t 20 -vf "telecine=pattern=23,setfield=tff" \
    -c:v mpeg2video -q:v 4 -flags +ildct+ilme results/clips/film.mpg
./openupscale.sh info results/clips/film.mpg
```

**Limits:** generated clips are not real episodes. Known weak spots are in [the roadmap](roadmap.md#stage-1-make-results-trustworthy-no-gpu).

## Inventory

```bash
scripts/inventory.py tv=/path/to/tv movies=/path/to/movies
```

It reads the header of every video, changes nothing, and writes `results/inventory/files.csv` (one row per file) and `summary.md` (sizes, codecs and hours for each title). Both name your
titles, so do not publish them.

## Blind rounds

The only measure here that decides anything. In the web app: **Videos** adds excerpts, **Judge** makes the round, you rank without names, and the names appear after you save
([how](testing.md#test-a-short-segment-in-the-web-app)). Without the web app:

```bash
./openupscale.sh compare results/clips/old.avi --models lanczos,span,anime --start 0 --seconds 5
```

It writes `A.mkv`, `B.mkv`, `C.mkv` and a sheet to a new folder in `output/compare/`, in random order. Play them, write down your ranking, and only then open `key.csv`.

For a result that means something, use at least eight clips of different titles for each kind of source, choose them before you see any upscale, keep `lanczos` in every round, and have a
second person rank them too. [The method in full](testing.md#pilot-method).

## Tell us

Your figures are welcome in an issue, with the card, the driver, the version, the command and the kind of clip. Leave out titles, folder names and all rows of `vsr` and `vsr-ultra`.
