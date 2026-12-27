# Plan: hidden AI grade for upscaled versions

Status, 2026-12-26: steps 2 to 6 are built. Step 1 (three real clips on the GPU) and step 7 (calibration) are open, so the rules file is `v0.json`, not `v1.json`: starting values from one generated clip. How to run step 1: [testing.md](../testing.md). "Unverified" below marks what was open when the plan was written.

Found while building, on the CPU with torch 2.14.1:

- torchmetrics still loads the ARNIQA regressor from its TorchScript file (with a deprecation warning), so nothing was converted.
- UVQ 1.5 runs unchanged. Its reader stretches every picture to 1920x1080 (it does not pad), the same for all versions.
- On one generated clip all measurements except faces (none in it) told good and bad copies apart the right way.
- `blurdetect` can read a sharpened copy as slightly softer when the picture is full of fine noise. Check it on real clips.
- A shift in overall brightness of more than 8 of 255 also trips the halo guard.
- Grading stops when a round waits for the GPU and starts again after it, so it does not delay a round.
- YuNet and SFace are a manifest group of their own, `grading-faces`, fetched only with `AI_GRADE_FACES=on`.
- Not done: the extra step in `scripts/gpu_smoke.sh`; `grader/trial.py` checks the real models instead.

## Goal

Grade every version in a blind round by machine: is it less blocky, cleaner and sharper than a plain resize, and does it stay true to the source and steady in motion? The grade is hidden while the owner judges, shown next to his ranking afterwards, and used to pre-screen new models only once it has been shown to agree with him.

The grade never decides a winner. The roadmap rule (six of eight held-out clips, no severe defect, judged by eye) stays.

## What the evidence says

The closest study is [Herb et al., QoMEX 2026](https://arxiv.org/abs/2605.25940): six upscalers including Lanczos and SeedVR2, clean and compressed sources, 28 valid viewers, 4K screen. Rank correlation (SRCC) with viewers, within the same source clip:

| Needs the true HD picture | SRCC | No reference (our case) | SRCC |
| --- | --- | --- | --- |
| LPIPS (AlexNet) | 0.88 | FasterVQA | 0.68 |
| DISTS | 0.85 | UVQ 1.5 | 0.60 |
| SSIM | 0.76 | FAST-VQA / DOVER | 0.58 / 0.55 |
| VMAF NEG / VMAF | 0.71 / 0.64 | MUSIQ / CLIP-IQA+ / NIQE | 0.48 / 0.44 / 0.43 |
| PSNR | 0.51 | Q-Align | 0.12 |

- The authors conclude that no tested model can replace viewers. No-reference models consistently overrate super-resolution, most of all oversharpened results.
- Other work differs, so one ranking of metrics is not settled: Q-Align reached 0.59 to 0.89 in the [AIM 2024 challenge](https://arxiv.org/html/2410.04225v1). On real photos, NIQE, PI, CLIP-IQA and MANIQA reached only 0.19 to 0.38 against human preference (RealSR and DRealSR sets, [arXiv 2503.13074](https://arxiv.org/html/2503.13074v1)).
- None of these studies used MPEG-4 DVD rips of old TV. Agreement on our material is unknown until measured.

So: use a few learned scores together with direct measurements of the defects we care about, compare only versions of the same clip, and measure the agreement.

**VMAF, PSNR, SSIM.** All compare with a reference. With no HD original, the only reference is the SD source, and a perfect score then means "changed nothing", blocks included. VMAF's [FAQ](https://github.com/Netflix/vmaf/blob/master/resource/doc/faq.md) says it was not trained with upsampled references. They cannot say which version looks better. SSIM is used below only as a "did it drift from the source" alarm.

## Chosen metrics

`B` is the plain Lanczos version of the same clip, made by `openupscale.sh`. Every value is read as version minus `B` on the same frames.

| Metric | Question | How | Role |
| --- | --- | --- | --- |
| Blockiness | are the 8x8 blocks gone? | ffmpeg [`blockdetect`](https://ffmpeg.org/ffmpeg-filters.html#blockdetect), after scaling the frame back to the source's coded size, `period_min=7:period_max=9` | grade |
| Sharpness | are edges crisp or soft and jagged? | ffmpeg [`blurdetect`](https://ffmpeg.org/ffmpeg-filters.html#blurdetect) at output size | grade |
| ARNIQA, `kadid10k` regressor | does a picture model see fewer defects? | [torchmetrics](https://lightning.ai/docs/torchmetrics/stable/image/arniqa.html); its training set includes pixelation, blur and oversharpening | grade |
| UVQ 1.5 | does a video quality model prefer it? | [google/uvq](https://github.com/google/uvq), PyTorch version | grade |
| Halo | ringing and oversharpening | share of pixels brighter or darker than the 3x3 source neighbourhood of `B`, beyond a tolerance | guard |
| Source match | did the picture drift? | scale both back to source size, SSIM (torchmetrics) against `B` | guard |
| Embedding match | was content invented? | DINOv2 ViT-S/14 patch features, 5th percentile of cosine similarity to `B` | guard |
| Faces | is it still the same person? | YuNet finds faces in `B`, SFace compares the same box in both | guard |
| Lettering | did text change? | PP-OCRv3 detection and CRNN reading, edit distance to the text read in `B` | guard |
| Flicker | does it shimmer? | motion from `B` (OpenCV DIS optical flow), warp frame t onto t+1, error in unoccluded areas, minus the same error for `B` | guard |

Why these: the grade metrics cover the owner's focus (blocks, edges) with two direct measurements and two independent learned opinions; the guards cover what learned scores are known to miss.

**Checked now.** `blockdetect` on one generated 640x480 clip, enlarged to 1440x1080 and scaled back: clean 1.05, MPEG-4 at `q=12` 10.1, the same after a deblocking filter 2.3. At output size the gap was much smaller (1.5, 4.1, 1.7), hence the scale-back. Blurring also lowered it (2.4), which is why sharpness must be read with it.

Known blind spots:

- "No blocks" can also mean "smeared". Waxy skin has no dedicated metric: only sharpness, ARNIQA and the owner's eye catch it.
- Sharpness rewards oversharpening; the halo guard is the counterweight. Halo and flicker are short custom code because no maintained library with a suitable licence was found.
- Flicker error is lower for blurry video and wrong where motion estimation fails. DIS needs no weights; torchvision RAFT-small is the alternative if it proves too coarse.
- Source match punishes removing noise as well as inventing detail, so it is an alarm, never "higher is better".
- DINOv2 sees large changes, not a slightly different nose. SFace and OCR are unreliable on small SD faces and letters. If `B` has no face over 48 source pixels, or no text that reads the same in three frames, the result is "not applicable", never "passed".

## Licences

The repo is AGPL-3.0 and meant to be public. Rule: nothing non-commercial in the repo, the image or the manifest.

| Part | Licence | Weights | Use |
| --- | --- | --- | --- |
| [torchmetrics](https://github.com/Lightning-AI/torchmetrics) 1.9.0 | Apache-2.0 | none | yes |
| [ARNIQA](https://github.com/miccunifi/ARNIQA) | Apache-2.0 | 112 MB plus 20 KB | yes |
| [UVQ 1.5](https://github.com/google/uvq) at commit `67e68337f1e7b41e80f703d97acc7d0777af4c9d` | Apache-2.0 | 31 MB, in the repo | yes |
| [DINOv2](https://github.com/facebookresearch/dinov2) ViT-S/14, the [timm copy](https://huggingface.co/timm/vit_small_patch14_reg4_dinov2.lvd142m) | Apache-2.0 (the X-ray and cell models in that repo are not) | 88 MB | yes |
| [timm](https://github.com/huggingface/pytorch-image-models) 1.0.32 | Apache-2.0 | none | yes |
| [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) | MIT | 0.2 MB | yes |
| [SFace](https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface) | Apache-2.0 in OpenCV Zoo; the original repo states no licence and it was trained on research face sets | 39 MB | optional, off until the owner agrees |
| [PP-OCRv3](https://github.com/opencv/opencv_zoo/tree/main/models/text_detection_ppocr) and [CRNN](https://github.com/opencv/opencv_zoo/tree/main/models/text_recognition_crnn) (English) | Apache-2.0 | 2.4 MB and 34 MB | yes |
| opencv-python-headless | Apache-2.0, bundles LGPL FFmpeg | none | yes |
| [LPIPS](https://github.com/richzhang/PerceptualSimilarity), in torchmetrics | BSD-2-Clause | AlexNet, 244 MB | step 8 only |

A code licence does not settle the terms of the training data. For ARNIQA (KADID-10k), UVQ and SFace those are unverified.

Rejected:

| Package | Why |
| --- | --- |
| [IQA-PyTorch / pyiqa](https://github.com/chaofengc/IQA-PyTorch) 0.1.17 | PolyForm Noncommercial plus S-Lab; its [weights](https://huggingface.co/chaofengc/IQA-PyTorch-Weights) are CC BY-NC-SA. This includes its TOPIQ, MUSIQ, MANIQA and NIQE versions |
| [DOVER](https://github.com/VQAssessment/DOVER), [FAST-VQA and FasterVQA](https://github.com/VQAssessment/FAST-VQA-and-FasterVQA), [CLIP-IQA](https://github.com/IceClear/CLIP-IQA) | S-Lab licence, non-commercial; DOVER also asks for torch 1.13 |
| [QualiCLIP](https://github.com/miccunifi/QualiCLIP) | CC BY-NC |
| [MUSIQ](https://github.com/google-research/google-research/tree/master/musiq) from Google | Apache-2.0, but JAX, and weaker than UVQ 1.5 in the study |
| MANIQA original | Apache-2.0, but about 0.4 s a frame and no evidence that it does better here |
| Q-Align (MIT) | 15 GB of GPU memory; results contradict each other |
| InsightFace models, RapidOCR | the first are [non-commercial](https://github.com/deepinsight/insightface); the second fetches models from vendor servers by default |

FasterVQA scored best without a reference. The owner may run it privately, outside this repo, if the chosen set fails the trust test. That is a separate decision.

## Fit and cost

Checked in the worker image: Python 3.12.3, torch 2.14.1+cu126, torchvision 0.29.1, numpy 2.5.3, ffmpeg 6.1.1 with `blockdetect` and `blurdetect`; no libvmaf, OpenCV, timm or torchmetrics.

| Item | Expectation | Basis |
| --- | --- | --- |
| ARNIQA | about 0.08 s a frame at 1440x1080, so 25 s for 300 frames; memory under 1 GB | [published benchmark](https://github.com/chaofengc/IQA-PyTorch/blob/main/tests/Efficiency_benchmark.csv): 0.042 s and 0.33 GB at 1080x800 on an RTX 3090, scaled by pixels |
| UVQ 1.5 | CPU: 18 s for 20 frames of 1080p on 4 cores; GPU time and memory unverified | its README |
| DINOv2, OpenCV models, ffmpeg filters | unverified | step 1 measures them |

- Pin `opencv-python-headless==4.13.0.92`: OpenCV 5 changed its model engine, and the older fixed-shape YuNet file is not suited to it.
- torchmetrics loads the ARNIQA regressor from an old TorchScript file. Whether torch 2.14.1 still accepts that call is unverified. If not, convert it once to safetensors.
- UVQ pins torch 2.8.0 and is not a pip package. Copy only the needed files, with licence and commit, and test on 2.14.1.

## Frames and baseline

- Grade the **review copies**: they are what the owner sees, and all copies of a clip have the same frame count and rate.
- `B` is always made. If `lanczos` is in the round, use its copy. Otherwise render a hidden baseline to `<round>/<clip>/baseline.mp4`: no `Output` row, no URL. If it fails, the round still becomes ready and the grade is "failed".
- Picture metrics and guards: 24 frames spread evenly, skipping the first and last half second, black frames and frames within two of a cut (found on `B` with `scdet`).
- Flicker: three runs of 12 consecutive frames without a cut, at 25, 50 and 75 percent of the clip.
- UVQ: its own reader at one frame a second. It pads or fits to 1920x1080; check on 1440x1080 that both versions are treated the same.
- Choose the frame list once per clip from `B` and use it for every version.

Eight clips with six engines is 1,152 graded frames plus baselines, about 100 s of ARNIQA by the estimate above.

## From numbers to a grade

Per version and clip:

1. `d` = median over frames of (version minus `B`), signed so that positive is better. Blockiness uses the difference of logarithms.
2. `z` = `d` divided by a fixed scale for that metric, limited to -2 to 2. The scale is the spread of `d` over the tuning clips.
3. `grade = 50 + 25 * (0.4 blockiness + 0.2 sharpness + 0.2 ARNIQA + 0.2 UVQ)`, limited to 0 to 100. **50 means "same as a plain resize".** The weights are a starting guess that follows the owner's focus.
4. Any guard past its limit adds a flag (`halo`, `drift`, `invented`, `face`, `lettering`, `flicker`) and caps the grade at 45, below plain resize.
5. If a grade metric fails, there is no grade. Do not fill gaps.

Limits are not guessed. Make control versions of tuning clips: harmless (re-encode, very light blur, very light sharpening) and harmful (strong blur, strong sharpening, added blocks, brightness flicker, a face or word swapped from another clip). Each limit is the worst harmless value plus a margin. If a guard does not separate the two groups, leave it out.

Scales, weights and limits live in one versioned file, `backend/app/grading/v1.json`. A change makes a new version. Raw metric values are always stored, so a new version can be tested without a GPU. Grades already given keep their version.

## Keeping it hidden

| Leak | Prevention |
| --- | --- |
| API fields | grades are in their own table. The round query does not load it; the service reads it only when the round is `scored` |
| Status | `grade_status` is null in every answer until `scored`, whether grading waits, runs, failed or is off |
| Timing | grading starts after the round is `ready` and all videos are published, and is one task for the whole round |
| Order | outputs are never sorted by grade or stored in grade order; labels stay shuffled as now |
| Results page | counts scored rounds only, as now |
| Files and logs | reports go to a work folder that no route serves; worker logs are not shown in the app |
| Influence on the grade | the grader gets file paths and output ids only, never engine names or human ranks |

The existing round answer already depends on `scored` in `backend/app/services/rounds.py`; the grade follows the same switch.

## Data and API

Migration `0002` (use the `migration-safety` skill):

- `rounds.grade_status`: `off`, `queued`, `running`, `done` or `failed`; existing rounds get `off`. Index (`grade_status`, `id`) for recovery.
- `output_grades`: integer key, `output_id` (foreign key), `version`, `grade` (nullable), `flags` (JSON), `metrics` (JSON, raw values for version and `B`), `created_at`. Unique on (`output_id`, `version`).
- Store similarity numbers only. Face embeddings, face crops and recognised text are never written to the database or logs.

`backend/app/schemas.py`:

- New `Grade`: `score` (or null), `version`, `flags`, `parts` (name, value, baseline value, better / same / worse / not applicable).
- `Output.grade: Grade | None`, `Round.grade_status: GradeStatus | None`, both null until scored.
- `Result`: `median_grade`, `flagged_clips`, `graded_clips`.
- New `Agreement`, served by a GET route under results: pair agreement, its 95 percent range, clips, titles, and `trusted`.

Then regenerate `backend/openapi.json` and the frontend types. SQL stays in the repository layer, one query per round, with a query-plan test for each new query.

## Where it runs

- `grader/grade_clips.py`: command line, run as a child process through `backend/app/worker/process.py`, so GPU memory is freed afterwards. Input is a JSON list of files; output is a JSON **file** (the process helper keeps only the last 8,000 characters of output). One class per metric behind a small interface, with a stand-in for tests, as `runner/upscale_frames.py` does.
- `backend/app/services/grading.py`: the arithmetic above and the agreement figures. Pure functions, no GPU.
- `backend/app/worker/grade.py`: claims the round, runs the grader, stores rows. New task `openupscale.grade_round` on the GPU queue, sent after `ready` is committed; `render.render_round` therefore needs the dispatcher.
- `recover.gpu` queues interrupted grading again. Time limit 30 minutes. Any failure only sets `grade_status = failed`.
- Packages: `grader/requirements.txt`, pinned, installed in `backend/worker.Dockerfile`. This leaves `runner/` to the [speed lane](release_plan.md). Do not install pyiqa.
- Weights: a `grading` group in `models/manifest.tsv` with checksums, fetched by `scripts/fetch_models.sh grading` and by the app's download action. Missing weights mean `off`.
- No downloads while grading: load from the model store, and give torch's own loader a temporary cache folder of links. No frame leaves the machine.

## What the owner sees after saving

- On each version, next to its name and his rank: `AI grade 68`, or `AI grade 45, flicker`, and "plain resize = 50". If grading is still running, "AI grade is being worked out", and the page keeps polling; `RoundView.svelte` now polls only while rendering.
- A closed "Why" section: one line per part in plain words, for example "Blocks: far fewer than plain resize".
- If plain resize was not in the round, a line says it was used as the hidden comparison.
- Results page: median grade and flagged clips per model, and one sentence on trust: "Experimental: agreed with you on 61 percent of 140 pairs", or "Agrees with you well enough to pre-screen".
- Same components and chips as now, no new colours. Never "best" from the grade alone.

## Measuring agreement before trusting it

- **Pair agreement**: within a clip, for every two versions the owner ranked differently, did the grade order them the same way? Average per clip, then over clips. Guessing gives 50 percent. Ties in his ranking are left out; a tie in the grade counts half.
- **Range**: bootstrap over source titles, not pairs, because pairs from one clip or show are not independent.
- **Compare with simple rules**: ARNIQA alone, UVQ alone, sharpness alone, "always the usual winner". If one matches the combined grade, use the simpler one.
- **Severe defects**: how many of the versions he marked severe did a guard flag, and how many good ones did it flag wrongly?
- **His own consistency**: repeat four clips in a later round. No grade can agree with him more than he agrees with himself.

**Trusted** needs all of these, on held-out clips only: at least 24 clips from 8 titles; pair agreement of at least 75 percent, with the lower end of the range above 65; better than every simple rule; at least 80 percent of severe defects flagged, from ten or more. These are starting values. If clips vary by about 25 points, 24 clips give roughly plus or minus 10, so fewer cannot support the claim.

- Fit new weights only on tuning clips, with weights not below zero, and test once on held-out clips. Fitting and testing on the same rounds proves nothing.
- Show results per kind of source, but do not claim trust for a kind with fewer than eight held-out clips.
- Trust does not carry over to a new type of model. For diffusion or video generators (SeedVR2), start again as experimental: that is where the published scores failed most.

**Pre-screening, once trusted**: grade a new model on eight fixed clips. Drop it before a blind round only if it is flagged or below 50 on six of eight. It never passes a model. Every fifth dropped model still goes to a blind round, to check the filter.

## Optional second check with a true answer

The strongest published scores need an HD original. Take HD titles the owner has, shrink them to 640x480, encode as MPEG-4 at the bitrate of real rips (read a few with `ffprobe`; [library.md](../library.md) does not list it), upscale with each engine and compare with the original using LPIPS. This ranks engines, not the owner's own clips, and only as well as the imitation matches real DVD rips. It runs by hand on tuning titles, outside blind rounds.

## Steps

Each step ends with its check. Steps 2 and 3 can run side by side once step 1 passes.

1. **Try the parts** (scratch in `.claude/tmp/`; GPU, book it first). In the worker image load each model, grade 24 frames at 1440x1080, record time and memory, check every item above marked unverified. Check: each metric orders clean, blocky, deblocked, blurred and oversharpened copies as expected on three real clips. Drop those that do not, and update this plan.
2. **Grader**: `grader/`, manifest group, worker image. Check: tests below; image builds; runs with the network off.
3. **Arithmetic and storage**: `grading.py`, `v1.json`, migration, repository. Check: fresh database and round trip; formula tests.
4. **Worker**: baseline, task, recovery, failure path. Check: a round with a stand-in grader ends `ready`, then `done`; a crashing grader leaves the round fully usable.
5. **API and hiding**: schema, service switch, contract. Check: the hiding tests, each seen to fail first.
6. **Page**: grade, "Why", results, trust sentence. Check: `npm run check`, build, and the page opened in a browser before and after scoring.
7. **Calibrate**: control versions, limits, scales; freeze `v1`. Run normal blind rounds; report agreement at 8, 16 and 24 held-out clips. Do not change `v1` in between.
8. **Optional**: the HD check above.

## Tests and gates

| Test | Proves |
| --- | --- |
| In `tests/backend/test_api_blind.py`, with stored grades in every `grade_status`: round, round list, results and video answers contain no grade, flag, version or status, and are identical whether or not grades exist | nothing leaks before scoring |
| Same round after scoring: every output has its grade | it is revealed |
| Generated clips on CPU: blocks raise blockiness, blur lowers sharpness, strong sharpening trips halo, brightness jumps trip flicker | each measurement points the right way |
| `B` graded against itself gives exactly 50 and no flags | the baseline is right |
| No face or no text gives "not applicable" | silence is not a pass |
| Grader fails, times out, or weights are missing: the round can still be judged | grading never blocks judging |
| Task delivered twice, or worker restarted: one row per output and version | safe recovery |
| Agreement on hand-made rankings: perfect, reversed, ties, one clip | the trust figure is right |

Tests use the stand-in model and need no GPU or weights; real models are checked by one extra step in `scripts/gpu_smoke.sh`. Place each test in a tier (`scripts/guards/tiers.toml`). Before merging: `.venv/bin/pre-commit run --all-files`, the same with `--hook-stage pre-push`, `.venv/bin/pytest`, frontend check, tests and build, a Trivy scan of the worker image, and the Python, API, database, Docker and Svelte rules in review.

## Owner decisions

1. Allow the face check? It compares faces, family included, on this machine only and keeps just a similarity number. Off until answered.
2. Is a non-commercial scorer acceptable for private use if the chosen set fails the trust test? Default: no.
