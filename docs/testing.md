# Testing and comparing

## Test a short segment in the web app

`./openupscale.sh start`, then <http://127.0.0.1:5480>.

1. **Videos:** pick the folder and episode, set the start time and length, and add the clip to the next round.
2. **Judge:** choose the kind of source, the height and two to six engines (keep `lanczos` in as the control), and
   create the round.
3. When it is ready, watch and rank A, B, C and so on. Names show after you save.

**Original** is the excerpt before upscaling, in step with the versions: press `o` for it alone, `s` for side by
side, `w` to wipe between it and a version. It is not ranked. Use it to see which defects were already in the source.
It fills the same space as the versions, which the browser does with a plain resize; `t` shows it in its own size
instead, pixel for pixel. It is the source's own pixels (H.264, CRF 8, colours written as BT.709 like the versions)
with only the motion repair every engine gets first: interlaced sources are deinterlaced to one frame per field,
telecined film goes back to its film frames, progressive video is untouched. A round rendered before 2026-12-27 gets
its originals by itself, cut again from the source, once the worker has nothing queued.

**Photos** are judged the same way: on **Photos**, preview a part of a photo and add it to the next round, then make the
round on **Judge** ([photos.md](photos.md#judge-models-on-your-own-photos)). There is no AI grade for photos.

A 10 s clip with six engines at 1080p took about six minutes on an A6000 with the server heavily loaded
(2026-12-26). `anime` is for animation.

## The AI grade

After a round is ready, a second task measures every version against a plain resize of the same clip: blocks,
sharpness, two learned scores, and guards for halos, drift, invented content, lettering and flicker. You see it only
after saving your scores. 50 means "same as a plain resize". It needs the `grading` weights (**Models**, then
Download the suggested ones, or `scripts/fetch_models.sh grading`); without them, or with `AI_GRADE=off`, rounds work as before.
`AI_GRADE_FACES=on` adds a face comparison (`grading-faces` weights). Faces and text are never stored, only numbers.

The scales and limits in `backend/app/grading/v1.json` come from a trial on three real clips (`v0.json` has the first
guesses, from a generated one). To check them on
real clips, cut three SD excerpts, then run the trial in the worker image:

```bash
mkdir -p results/grader-trial
ffmpeg -ss 300 -i "<episode>" -t 20 -map 0:v:0 -c:v ffv1 results/grader-trial/1.mkv   # also 2.mkv and 3.mkv
docker run --rm --gpus '"device=0"' --network none -w /app -v "<model store>":/models:ro \
    -v "$PWD/results/grader-trial":/trial openupscale-worker:local \
    python -m grader.trial --out /trial/out /trial/1.mkv /trial/2.mkv /trial/3.mkv
```

It prints `ok` or `MISS` for each measurement, the time and GPU memory used, and suggested scales and limits. New
values go in a new rules file (the next number, now `v2.json`) with `CURRENT_VERSION` in `backend/app/services/grading.py`; never edit a
rules file that has been used.

## Start here when the GPUs are free

Read [roadmap.md](roadmap.md) first. Check `nvidia-smi` and that other projects have finished.

```bash
./openupscale.sh setup --build     # fetch weights, build the model runner and the app
./openupscale.sh doctor            # check it all
scripts/gpu_smoke.sh 0             # every engine on a 2 s generated clip, two on a photo; add names to run only some
./openupscale.sh compare "<video>" --models lanczos,span,x2plus,vsr,general --seconds 20
```

On 2026-12-26 all eight engines passed `gpu_smoke.sh` on an A6000 (size, frame count and similarity to a plain
resize on a generated clip; picture quality is not judged by it). Until motion detection is confirmed on real titles, set `--motion` by hand.

| Engine | Model | Runs in |
| --- | --- | --- |
| `lanczos` | plain resize, the control | runner |
| `span` | 2xLiveActionV1_SPAN | runner |
| `x2plus`, `x4plus`, `anime`, `general` | RealESRGAN_x2plus, RealESRGAN_x4plus, realesr-animevideov3, realesr-general-x4v3 | runner |
| `vsr`, `vsr-ultra` | NVIDIA Video Super Resolution, quality High and Ultra | runner |

`realesr-animevideov3` and `realesrgan-plus`, the names used while video2x ran those models, still mean `anime` and
`x4plus`. The weight folder is `MODEL_STORE_DIR`, set in `.env` (ignored by git); it defaults to `weights/`.

## Inventory

```bash
scripts/inventory.py tv=/path/to/tv movies=/path/to/movies --summary results/inventory/summary.md
```

The summary names your titles, so keep it in `results/`, which git ignores. Reads headers only; about two minutes for 4,600 files over the network.

## Without a GPU

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest
```

The tests generate their own clips. They cover motion detection, exact recovery of telecined pictures,
field-rate deinterlacing, a whole run with the plain-resize engine, the blind comparison, and the engine call
(with a stand-in for Docker). For photos they cover reading and writing every format, colour and metadata
(`tests/photos/`), the command line (`tests/test_photo_cli.py`) and tiling with a small model (`tests/test_tiles.py`);
the photo tests need ExifTool (`libimage-exiftool-perl`). They do not run a real model. Motion detection is sampled on 12 kinds of lossy clip; all 48
run with `.venv/bin/pytest -m motion_grid tests/test_motion.py`, by itself when a merge changes `scripts/motion.sh`.

The web pages are tested in a simulated browser with a stand-in API: `npm --prefix frontend test`. That browser plays no
video, so look at the viewer in a real one (Firefox and Chromium) after changing it.

## On the GPU

Check the cards are free (`nvidia-smi`), then:

```bash
scripts/gpu_tests.sh 0      # the runner's route through the card and the photo models, in the runner image
scripts/gpu_smoke.sh 0      # each engine on a 2 s generated clip: size and frame count; two on a photo
scripts/bench.py "<video>" --gpu 0   # every engine end to end on one video
```

`bench.py` runs each engine three times through `openupscale.sh` and prints frames per second of the whole run,
seconds per stage, use of the card, its decoder and encoder, memory, and the route that was taken. Runs made while
the machine was busy are marked and do not count. It then compares every picture with the same model in full
precision in PyTorch. An engine passes at 50 dB or more with no value further off than 3 of 255; the same check
runs on the first 8 pictures of every normal run, and an engine that fails it is replaced by the next: TensorRT,
then PyTorch, then PyTorch in full precision. `--engines span,anime` runs some, `--no-check` skips the comparison.
NVIDIA's licence keeps timings of its VSR private: do not publish those rows.

`scripts/photo_bench.py --gpu 0` times the photo models by size and format on generated photos. On a busy machine its
figures are worthless.

Three more scripts go wider, on clips of your own ([how to run and read each one](reproduce.md)):

- `scripts/media_matrix.py clip.avi --gpu 0` runs every model, codec and option, and with `--also` other files, and checks each result in full: pictures, size, length, colour tags, sound, subtitles, chapters. It ends with an error when one is wrong.
- `scripts/quality.py good.mkv --gpu 0` shrinks and damages a good clip, and says how near each model comes to it again. Results and what they mean: [quality.md](quality.md).
- `scripts/codec_quality.py clip.avi --gpu 0` gives size, loss and speed for each codec and quality word. Results: [encoding.md](encoding.md#every-codec-and-word).

What they found is in [models.md](models.md#what-was-checked).

The start of the route says who decoded. That is the CPU, unless `OPENUPSCALE_DECODE=card` is in the environment: then it
is `nvdec` where the card gives the same pictures, or `cpu` with the reason in the report (`decode_fell_back`). The card
is no faster and does not notice damaged files; it only spares the CPU a little.

The first use of a model on a kind of card builds its TensorRT engine, which takes half a minute to some minutes.
It is kept in `engines/` in the model store, or in `ENGINE_CACHE_DIR`, and can be deleted at any time.

## Comparing with other tools

`scripts/tool_comparison/compare.py` runs the same clip through OpenUpscale, video2x and trtvideo; method and results
are in [comparison.md](comparison.md).

## Comparing engines

```bash
./openupscale.sh compare "<video>" --start 300 --seconds 10
```

This writes `A.mkv`, `B.mkv`, `C.mkv`, `sheet.png` and `key.csv` to a new folder under `output/compare/`, in
random order. Watch the clips in motion, write down your ranking, then open `key.csv`. `lanczos` (plain resize)
is the control: an engine that does not beat it is not worth its time. `x4plus` is very slow.

## Pilot method

From the [main report](research/openprocessor-tv-restoration.md), sections 17 and 18. The thresholds are starting
values.

**Clips.** 20 seconds each, six per group: clean DVD rips; film with pulldown or edits; true interlaced; hard
material (black and white, animation, camcorder and phone). In each group use four for tuning and hold two back,
from different episodes. Include dark faces, pans, credit rolls, logos, crowds and hard cuts. Record the time
ranges, source and settings.

Scenes that show faults, by kind of source:

| Source | Scenes |
| --- | --- |
| clean DVD or digital | close-up with dialogue, fabric or hair, station logo, low light, slow pan, closing credits |
| film with pulldown | pan across faces, hard cut, subtitled dialogue, fade under a title, wide and close shots in turn, an edit in the credits |
| true interlaced | horizontal pan, thin diagonal lines, hands in motion, stage lighting, moving camera, scrolling text |
| tape, home video | smeared colour, noise in shadows, torn lines at the lower edge, wobbling lines, faces in low light, fast zoom |

Start each clip a few seconds before the part you judge, so that filters and models that look back have pictures to look at.
Keep the first run of a model apart from later ones: it includes start-up.

Kinds of show to start with. "Motion" is what `./openupscale.sh info` reported on 2026-12-24 for one episode; check by eye.

| Source | Why | Motion |
| --- | --- | --- |
| 1990s sitcom, 640x480 | the baseline: live action | progressive |
| 1960s sitcom | black and white, combed edges survive field matching | bob |
| children's series on PAL DVD, 720x576 | interlaced animation | bob |
| a show at 352x240 | very low resolution | progressive |
| 1960s cartoon | drawn animation | progressive |

**Order.** Change one thing at a time.

| Test | Hold constant, vary | Decide |
| --- | --- | --- |
| 1. Motion, no model | same windows; field order, film match, deinterlacer | lock cadence and geometry; fix sync first |
| 2. Picture | same progressive frames; D0 Lanczos, D1 SPAN, D2 x2plus, D3 weak cleanup then D1, D4 temporal on failures; NVIDIA VSR | blind preference in motion |
| 3. Runtime | same model and settings; three warm runs, median and range | cost per finished hour |
| 4. Encoder | same restored frames; HEVC p5 or p6, CQ 17, 19, 21 | smallest file that looks the same |

**Accept** an engine for a kind of source only if it wins six of eight held-out clips with no severe defect: new
features, changed lettering, altered faces, waxy skin, halos or flicker. A tie or a loss keeps the plain resize.
Scores such as PSNR or VMAF only flag regressions.

**Check the finished file**: frame count matches the motion route, start and end times, audio offset, chapters,
languages, subtitles and closed captions.

## Adding an engine

For an image model that [Spandrel](https://github.com/chaiNNer-org/spandrel) can load: describe it in
`models/engines.tsv`, which the web app offers its models from, add its weights to `models/manifest.tsv` and `SPANDREL_WEIGHTS` in `runner/weights.py`, its name to `engines` in `openupscale.sh` and
`ENGINES` in `runner/upscale_frames.py`, and to `scripts/gpu_smoke.sh`.

For a photo model, the row in `models/engines.tsv` says `photo` (or `video,photo`) under `media`, `upscale` or `clean`
under `step`, and the tile and margin in pixels that it is cut into; a licence that asks for a credit needs the `credit`
line. Its weights go in the group `photo` of `models/manifest.tsv` (`photo-trial` while it is not to be downloaded by
setup) and in `PHOTO_WEIGHTS` in `runner/weights.py`, or `SPANDREL_WEIGHTS` when it serves videos too. It runs in full
precision unless `HALF` in `runner/photo_models.py` says otherwise: add it there only after `tests/gpu/test_tiles.py`
shows that half precision gives the same picture. A cleaning model also needs its choice in the app
(`backend/app/services/photo_options.py`) and on the command line (`--clean`).
