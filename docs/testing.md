# Testing and comparing

## Start here when the GPUs are free

Read [roadmap.md](roadmap.md) first: some open defects would spoil a comparison.

1. `nvidia-smi`, then `./openupscale.sh setup` and `scripts/gpu_smoke.sh 0`. The GPU path has never run since
   motion handling was added.
2. Until motion detection is fixed, set `--motion` by hand for every title.
3. `./openupscale.sh compare` on one clip each from the clip set below; rank them before opening `key.csv`.
4. Run one full episode, then check length, audio sync, chapters and subtitles yourself.

## Inventory

```bash
scripts/inventory.py tv=/path/to/tv movies=/path/to/movies --summary docs/library-inventory.md
```

Reads headers only; about two minutes for 4,600 files over the network.

## Without a GPU

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest
```

The tests generate their own clips. They cover motion detection, exact recovery of telecined pictures,
field-rate deinterlacing, a whole run with the plain-resize engine, the blind comparison, and the engine call
(with a stand-in for Docker). They do not run a model.

## On the GPU

Check the cards are free (`nvidia-smi`), then:

```bash
scripts/gpu_smoke.sh 0      # each engine on a 2 s generated clip: size and frame count
```

## Comparing engines

```bash
./openupscale.sh compare "<video>" --start 300 --seconds 10
```

This writes `A.mkv`, `B.mkv`, `C.mkv`, `sheet.png` and `key.csv` to a new folder under `output/compare/`, in
random order. Watch the clips in motion, write down your ranking, then open `key.csv`. `lanczos` (plain resize)
is the control: an engine that does not beat it is not worth its time. `realesrgan-plus` is very slow (about
1 fps in March 2026).

## Clip set

Paths are under the TV library. "Motion" is what `./openupscale.sh info` reported on 2026-12-24 for one episode.

| Show | Why | Motion |
| --- | --- | --- |
| Sample Programme, season 7 | baseline, 640x480 live action | progressive |
| a black and white sitcom, season 1 | black and white, combed edges survive field matching | bob, check by eye |
| an interlaced cartoon | 720x576 interlaced animation | bob |
| a 352x240 show | 352x240, very low resolution | progressive |
| a drawn cartoon | 2D animation | progressive |

The wider 24-clip method and blind-review sheets are in `third_party/tv-restoration-lab/`.

## Adding an engine

Add its name to `check_model` in `openupscale.sh`, run it in `upscale_one` so that it turns `$source` into
`$picture`, and add it to `gpu_smoke.sh`. Candidates, none integrated yet: `2xLiveActionV1_SPAN` and
`RealESRGAN_x2plus` through [trtvideo](https://github.com/egor-fedorov/trtvideo), SeedVR2, FlashVSR,
NVIDIA Video Super Resolution ([notes](research/nvidia.md)). See
[the review](research/review-2026-12-24.md).
