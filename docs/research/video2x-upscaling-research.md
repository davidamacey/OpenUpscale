# Video Upscaling Research: Video2X & Alternatives

**Date:** March 19, 2026

---

## Executive Summary

**Recommended fastest path:** Use **Video2X 6.4.0** via the official Docker image with GPU passthrough on the A6000. It's the most mature open-source video upscaler with Docker support, Real-ESRGAN integration, and Vulkan-based GPU acceleration. For 203 episodes, wrap it in a simple bash loop reading from NAS and writing to NVME.

**Expected timeline:** At ~2-5 fps (480p to 1080p, 4x Real-ESRGAN), each 22-minute episode (~31,500 frames) takes roughly 2-4 hours. The full 203-episode batch would take **17-34 days** of continuous processing. A 2x upscale or faster model could cut this significantly.

---

## 1. Video2X Deep Dive

### Project Overview

- **Repository:** [github.com/k4yt3x/video2x](https://github.com/k4yt3x/video2x)
- **Latest version:** 6.4.0 (January 24, 2025)
- **Language:** C/C++ rewrite (v6.0+ replaced the old Python codebase)
- **License:** ISC (very permissive)
- **Stars:** 10,000+

### Supported Models & Processors

| Processor | Backend | Best For | Scale Factors |
|-----------|---------|----------|---------------|
| **Real-ESRGAN** | ncnn + Vulkan | Live-action, general content | 2x, 4x |
| **Real-CUGAN** | ncnn + Vulkan | Anime, 2D animation | 2x, 3x, 4x |
| **RIFE** | ncnn + Vulkan | Frame interpolation (24→60fps) | N/A |
| **Anime4K** | libplacebo + Vulkan | Fast anime upscaling | Various |
| **Custom GLSL** | libplacebo | Any MPV-compatible shader | Various |

**Key models for Sample Programme (live-action):**
- `realesr-animevideov3` — despite the name, works well for general video
- `realesrgan-x4plus` — highest quality for real-world content
- `realesrgan-x4plus-anime` — anime-specific, skip for this project

### GPU Requirements

- **API:** Vulkan 1.2+ (NOT CUDA — Video2X v6 uses ncnn/Vulkan exclusively)
- **NVIDIA:** Kepler (GTX 600) or newer — A6000 is fully supported
- **VRAM:** 2GB minimum, more = larger tiles = faster processing
- **A6000 advantage:** 48GB VRAM means maximum tile sizes with zero memory pressure

### Docker Image

- **Registry:** GitHub Container Registry (GHCR)
- **Image:** `ghcr.io/k4yt3x/video2x:6.4.0` (also tagged `latest`)
- **Also on Docker Hub:** `k4yt3x/video2x` (7 stars, but GHCR is the primary)
- **Requirements:** NVIDIA Container Toolkit (`nvidia-docker2`) for GPU passthrough

### CLI Options (v6.4.0)

```
video2x [options]
  -i <path>          Input file
  -o <path>          Output file
  -p <processor>     realesrgan | realcugan | rife | libplacebo
  -s <factor>        Scale factor (2, 3, 4)
  -w <pixels>        Output width
  -h <pixels>        Output height
  -g <id>            GPU device index
  -l, --list-gpus    List available GPUs
  -c <codec>         Output codec (libx264, libx265, libx264rgb, etc.)
  -e <key=value>     Extra FFmpeg encoder options (repeatable)
  --realesrgan-model <name>    Model selection
  --libplacebo-shader <path>   Custom GLSL shader
```

### What Video2X Does NOT Have (Natively)

- **No built-in directory/batch mode** in the CLI — it processes one file at a time
- Batch processing requires a wrapper script (see Quick-Start Guide below)
- The GUI supports batch, but that's not useful for Docker/headless

---

## 2. Quick-Start Guide: Docker on A6000

### Prerequisites

```bash
# Ensure NVIDIA Container Toolkit is installed
sudo apt-get install -y nvidia-container-toolkit
sudo systemctl restart docker

# Verify GPU is visible to Docker
docker run --rm --gpus all nvidia/cuda:12.0-base nvidia-smi
```

### Pull the Image

```bash
docker pull ghcr.io/k4yt3x/video2x:6.4.0
```

### Process a Single Episode

```bash
# Mount NAS input and NVME output as volumes
docker run --gpus all -it --rm \
  -v /media/tv:/input:ro \
  -v /mnt/nvme/upscaled:/output \
  ghcr.io/k4yt3x/video2x:6.4.0 \
  -i "/input/S01E01.mkv" \
  -o "/output/S01E01_upscaled.mkv" \
  -p realesrgan \
  -s 4 \
  --realesrgan-model realesr-animevideov3 \
  -c libx265 \
  -e crf=18 \
  -e preset=slow
```

### Batch Process All Episodes

```bash
#!/bin/bash
# batch_upscale.sh — Process all episodes from NAS to NVME

INPUT_DIR="/media/tv"
OUTPUT_DIR="/mnt/nvme/upscaled"
IMAGE="ghcr.io/k4yt3x/video2x:6.4.0"
LOG_FILE="$OUTPUT_DIR/upscale.log"

mkdir -p "$OUTPUT_DIR"

# Find all video files and process sequentially
find "$INPUT_DIR" -type f \( -name "*.mkv" -o -name "*.mp4" -o -name "*.avi" \) \
  | sort | while read -r file; do
    filename=$(basename "$file")
    outname="${filename%.*}_upscaled.mkv"

    # Skip if already processed
    if [ -f "$OUTPUT_DIR/$outname" ]; then
        echo "[SKIP] $filename already exists" | tee -a "$LOG_FILE"
        continue
    fi

    echo "[START] $(date) — Processing $filename" | tee -a "$LOG_FILE"

    docker run --gpus all --rm \
      -v "$INPUT_DIR:/input:ro" \
      -v "$OUTPUT_DIR:/output" \
      "$IMAGE" \
      -i "/input/$filename" \
      -o "/output/$outname" \
      -p realesrgan \
      -s 4 \
      --realesrgan-model realesr-animevideov3 \
      -c libx265 \
      -e crf=18 \
      -e preset=slow

    if [ $? -eq 0 ]; then
        echo "[DONE] $(date) — $filename completed" | tee -a "$LOG_FILE"
    else
        echo "[FAIL] $(date) — $filename FAILED" | tee -a "$LOG_FILE"
    fi
done

echo "Batch processing complete. $(date)" | tee -a "$LOG_FILE"
```

### Quality Settings & Model Selection

| Setting | Recommendation | Notes |
|---------|---------------|-------|
| **Model** | `realesr-animevideov3` | Best general-purpose; despite "anime" name, handles live-action well |
| **Scale** | `-s 2` (480p→960p) or `-s 4` (480p→1920p) | 2x is much faster; 4x gives true 1080p |
| **Codec** | `libx265` | Best compression for archival |
| **CRF** | `18` | Visually lossless; lower = bigger files |
| **Preset** | `slow` | Good quality/speed tradeoff for encoding |

### Performance Estimates on A6000

No official A6000 benchmarks exist for Video2X, but extrapolating from available data:

| Operation | Estimated FPS | Time per Episode (~31,500 frames) |
|-----------|--------------|-----------------------------------|
| 480p → 1080p (4x Real-ESRGAN) | 2-5 fps | 2-4 hours |
| 480p → 960p (2x Real-ESRGAN) | 5-12 fps | 45 min - 1.5 hours |
| 480p → 1080p (Anime4K shader) | 15-30 fps | 17-35 min |

**A6000 advantages:**
- 48GB VRAM allows maximum tile sizes (no tiling overhead)
- 10,752 CUDA cores provide strong Vulkan compute
- 768 GB/s memory bandwidth feeds the ncnn pipeline efficiently

**Note:** Video2X v6 uses Vulkan, NOT CUDA directly. The A6000's Vulkan support is excellent. No CUDA toolkit version compatibility issues — Vulkan drivers are bundled with the standard NVIDIA driver.

---

## 3. Alternatives Comparison

### Topaz Video AI (Commercial — $299)

- **Quality:** Best-in-class, ~10-15% better than Video2X on live-action
- **Speed:** 5-10x faster than Video2X
- **Batch processing:** Built-in queue system
- **Limitation:** Commercial, no Docker/CLI, Windows/Mac only
- **Verdict:** Best quality but not suitable for headless Linux/Docker workflow

### Real-ESRGAN (Standalone)

- **Repo:** [github.com/xinntao/Real-ESRGAN](https://github.com/xinntao/Real-ESRGAN)
- **Also:** `Real-ESRGAN-ncnn-vulkan` for compiled binary
- **Handles:** Images only — need ffmpeg pipeline for video
- **Verdict:** Video2X already wraps this; no advantage going standalone

### Upscayl

- **Type:** GUI-first, Electron-based
- **CLI:** Community `upscayl-cli` exists on GitHub
- **Video support:** Manual frame extraction workflow only
- **Docker:** None official
- **Verdict:** Not suitable for bulk video processing

### Dandere2x

- **Approach:** Only upscales changed regions between frames (much faster)
- **Status:** Largely abandoned, last significant updates in 2021
- **Verdict:** Interesting concept but unmaintained; skip

### RealSR-ncnn-vulkan

- **Repo:** [github.com/nihui/realsr-ncnn-vulkan](https://github.com/nihui/realsr-ncnn-vulkan)
- **Type:** Image upscaler with directory batch mode
- **Multi-GPU:** Supports `--gpu-id 0,1,2`
- **Docker:** No official image
- **Verdict:** Fast image upscaler but no video pipeline; Video2X already uses ncnn

### Waifu2x-Extension-GUI

- **Platform:** Windows only
- **CLI/Docker:** No
- **Verdict:** Not suitable for Linux/Docker workflow

---

## 4. CUDA / Vulkan Compatibility Note

**Important:** Video2X v6 does NOT use CUDA directly. It uses **Vulkan** via the ncnn framework. This means:

- No CUDA version compatibility concerns (CUDA 13.0 is irrelevant)
- No cuDNN required
- Works with any NVIDIA driver that supports Vulkan 1.2+
- The A6000 with driver 525+ is fully compatible
- The Docker container includes all ncnn/Vulkan dependencies

You just need:
1. NVIDIA driver >= 525 (for Vulkan 1.2+ support)
2. `nvidia-container-toolkit` installed on the host

---

## 5. Recommendation: Fastest Path to Bulk Processing

### Step 1: Verify Infrastructure (30 min)
```bash
nvidia-smi                          # Check driver version
sudo apt-get install -y nvidia-container-toolkit
sudo systemctl restart docker
docker run --rm --gpus all nvidia/cuda:12.0-base nvidia-smi
```

### Step 2: Test Single Episode (2-4 hours)
```bash
docker pull ghcr.io/k4yt3x/video2x:6.4.0

docker run --gpus all -it --rm \
  -v /path/to/episodes:/input:ro \
  -v /path/to/output:/output \
  ghcr.io/k4yt3x/video2x:6.4.0 \
  -i "/input/S01E01.mkv" \
  -o "/output/S01E01_test.mkv" \
  -p realesrgan -s 4 \
  --realesrgan-model realesr-animevideov3 \
  -c libx265 -e crf=18
```

### Step 3: Evaluate Quality
- Compare original vs upscaled side by side
- If too soft: try `realesrgan-x4plus` model instead
- If too slow: try `-s 2` (2x instead of 4x)

### Step 4: Deploy Batch Script
- Use the `batch_upscale.sh` script from Section 2
- Run in `tmux`/`screen` session
- Monitor via the log file

### Step 5: Full Run Timeline

| Scale | Per Episode | Total (203 eps) | NVME Space Needed |
|-------|-------------|-----------------|-------------------|
| 4x (1080p) | ~3 hours | ~25 days | ~400-600 GB |
| 2x (960p) | ~1 hour | ~8-9 days | ~200-300 GB |

---

## 6. Potential Optimizations

1. **2x upscale first:** 480p → 960p is much faster and still a huge quality improvement
2. **Parallel processing:** Run 2 Docker containers on the A6000 (24GB each) for ~1.5x throughput
3. **Anime4K shaders:** Much faster (15-30 fps) if quality is acceptable — test first
4. **RIFE frame interpolation:** Can also bump 24fps → 60fps as a separate pass if desired
5. **Custom encode settings:** Use `-e preset=medium` instead of `slow` for faster encoding

---

## Sources

- [Video2X GitHub Repository](https://github.com/k4yt3x/video2x)
- [Video2X Container Documentation](https://docs.video2x.org/running/container.html)
- [Video2X CLI Documentation](https://docs.video2x.org/running/command-line.html)
- [Video2X Docker Image (GHCR)](https://github.com/k4yt3x/video2x/pkgs/container/video2x)
- [Video2X Docker Hub](https://hub.docker.com/r/k4yt3x/video2x)
- [Real-ESRGAN-ncnn-vulkan](https://github.com/xinntao/Real-ESRGAN-ncnn-vulkan)
- [RealSR-ncnn-vulkan](https://github.com/nihui/realsr-ncnn-vulkan)
- [Upscayl CLI](https://github.com/yashschandra/upscayl-cli)
- [Video2X Review (AIArty)](https://www.aiarty.com/ai-video-enhancer/video2x.htm)
- [Video2X vs Topaz Comparison](https://www.yeschat.ai/blog-Comparing-Free-vs-Paid-Video-Upscaling-Video2X-vs-Topaz-Labs-Video-AI-4530)
- [Open Source Video Upscalers Comparison](https://unifab.ai/resource/open-source-video-upscaler)
