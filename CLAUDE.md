# Video Upscaler — Claude Context

## Project Purpose

Batch upscaling/restoration pipeline for old TV show episodes (DVD rips, SD content) to 1080p/4K.
Primary test case: Sample Programme (203 episodes, .avi XviD, 34.9 GB total).

IMPORTANT SAFETY RULE: The NAS at /media/tv/ is READ-ONLY. NEVER modify, move, or
delete any files there. Only READ from the NAS. All output goes to a separate output directory.

## NAS Layout

```
/media/tv/
└── Sample Programme/
    ├── Sample Programme Season 1/   (432x320, XviD)
    ├── Sample Programme Season 2/   (432x320–496x368, XviD)
    ├── Sample Programme Season 3/   (496x368, XviD)
    ├── Sample Programme Season 4/   (512x384, XviD)
    ├── Sample Programme Season 5/   (512x384, XviD)
    ├── Sample Programme Season 6/   (640x480, XviD, different filename format)
    ├── Sample Programme Season 7/   (640x480, XviD)
    └── Sample Programme Season 8/   (640x480, XviD)
```

## Episode Naming Conventions (vary by season)

- Seasons 1–5: `Sample Programme - 101 - Pilot.avi`  (flat SXXYY numeric format)
- Season 6:    `Sample.Programme.S06E01.DVDRip.XviD-GROUP.avi`  (dotted scene format)
- Seasons 7–8: `S7E18 - Episode Title.avi`  (compact SxExx format)

Parsing handled by `src/utils/episode_parser.py` with regex for all three formats.

## Recommended Test File

```
/media/tv/Sample Programme/Sample Programme Season 7/S7E18 - Episode Title.avi
```
- Size: 162.8 MB, Duration: 22.2 min, Resolution: 640×480 (best source quality)

## Source Video Specs

| Seasons | Resolution | Video kbps | FPS |
|---------|-----------|------------|-----|
| 1–3 | 432×320 – 496×368 | 730–880 | 29.97 |
| 4–5 | 512×384 | ~880 | 29.97 |
| 6–8 | 640×480 | ~883 | 29.97 |

Audio: MP3, 48 kHz stereo, 128–165 kbps. Some episodes have multiple audio tracks.

## GPU

- GPU0: NVIDIA RTX A6000, 48 GB VRAM (primary for upscaling)
- GPU1: NVIDIA RTX 3080 Ti, 12 GB VRAM
- GPU2: NVIDIA RTX A6000, 48 GB VRAM (second A6000)
- Driver: 580.126.20, CUDA 13.0 (host) — containers use CUDA 12.4 image
- Use CUDA device 0 (first A6000) by default
- FP16 enabled for all SR models
- Default tile_size: 1024 (safe on 48 GB A6000)
- Set CUDA_VISIBLE_DEVICES=0 in all subprocess calls

## Project Structure

```
video-upscaler/
├── process.py              # Single episode CLI
├── batch_process.py        # Batch processing CLI
├── requirements.txt
├── PLAN.md                 # Full architecture plan
├── src/
│   ├── pipeline/           # Modular stage classes
│   ├── models/             # Model download and management
│   ├── batch/              # Batch orchestration + SQLite tracker
│   └── utils/              # GPU, video, logging, episode parsing
├── configs/
│   ├── default.yaml        # Base config
│   ├── presets/            # fast / balanced / quality
│   └── shows/              # Per-show overrides
├── scripts/
│   ├── download_models.py  # Download model weights
│   └── test_setup.py       # Environment verification
├── weights/                # Model weights (gitignored, ~1 GB total)
├── temp/                   # Temp frames (gitignored, up to 30 GB/episode)
└── logs/                   # Processing logs (gitignored)
```

## Development Phases

- Phase 1 (MVP): Real-ESRGAN per-frame, DONE — start here
- Phase 2: RealBasicVSR (temporal consistency) — next
- Phase 3: CodeFormer face restoration
- Phase 4: RIFE frame interpolation

## Key Commands

```bash
# Create venv (first time only — .venv is not committed)
python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt

# Activate venv (subsequent sessions)
source .venv/bin/activate

# Check GPU
python scripts/test_setup.py

# Download models
python scripts/download_models.py --phase 1

# Process single episode
python process.py \
  --input "/media/tv/Sample Programme/Sample Programme Season 7/S7E18 - Episode Title.avi" \
  --output-dir /output/sample_programme \
  --preset balanced

# Process full show
python batch_process.py \
  --show-dir "/media/tv/Sample Programme" \
  --output-dir /output/sample_programme \
  --config configs/shows/sample_programme.yaml \
  --preset balanced

# Resume interrupted batch
python batch_process.py --resume --db batch_progress.db
```

## Important Notes

- Always use FP16 (half_precision: true) — RTX A6000 benefits significantly
- tile_size=1024 is optimal for RTX A6000; reduce to 512 if models are changed
- The XviD codec in these AVIs requires libxvid/ffmpeg with full codec support
- Some early season files have non-standard aspect ratios — always check SAR/DAR
- Audio must be stream-copied (not re-encoded) to preserve original quality
- After SR x4, output is typically 2560×1920 (from 640×480); downscale to 1920×1080
- For 432×320 source: 4x = 1728×1280; scale to 1920×1080 with padding or crop
- The batch tracker uses SQLite at `batch_progress.db` in the working directory
- Log level: INFO by default; use --verbose for DEBUG; --quiet for WARNING+

## Common Issues

- OOM on GPU: Reduce tile_size in config (512 → 256) or set half_precision: true
- XviD decode errors: Ensure ffmpeg built with --enable-libxvid and avisynth support
- Slow encoding: Use --preset fast (CRF 23, medium) for quick testing
- Missing audio: Check if source has multiple tracks with ffprobe; specify --audio-track

## Video2X Integration (Docker, Vulkan/ncnn)

Alternative upscaling pipeline using Video2X 6.4.0 — no CUDA required, uses Vulkan.
Separate from the custom PyTorch pipeline; uses `docker-compose.video2x.yml`.

### Pipeline

Two-stage per episode:
1. **Video2X** (Docker, GPU 0): 2x Real-ESRGAN upscale → H.265 temp file
2. **ffmpeg** (host): scale to 1920×1080 with black bars (4:3 content in 16:9)

Output: `output/Sample Programme/Season X/S{s}E{e} - Title.mkv`

### Commands

```bash
# Verify Video2X CLI flags (run after first docker pull)
bash scripts/test_single.sh --help-only

# Test with S7E18 "Episode Title" (22 min, 640x480)
bash scripts/test_single.sh

# Check how many episodes are done
bash scripts/check_progress.sh

# Process all 8 seasons (dry run first)
bash scripts/batch_upscale.sh --dry-run
bash scripts/batch_upscale.sh

# Resume interrupted batch (already-done episodes are skipped automatically)
bash scripts/batch_upscale.sh
```

### Key Notes

- Image: `ghcr.io/k4yt3x/video2x:6.4.0` — uses Vulkan/ncnn (NOT CUDA)
- GPU selection: `NVIDIA_VISIBLE_DEVICES=0` in container = RTX A6000 (GPU 0)
- Source 640×480 → 2x → 1280×960 → ffmpeg scale → 1920×1080 (black bars)
- Source 432×320 → 2x → 864×640 → ffmpeg scale → 1920×1080 (more black bars)
- Audio is always stream-copied from the Video2X output (no re-encode)
- Temp files prefixed `.tmp_` in each season output dir; cleaned up on success
- If Video2X CLI flags change, verify with `--help-only` and update batch_upscale.sh
