# video-upscaler Dockerfile
# Multi-stage build: builder stage installs Python deps, final stage is lean runtime.
#
# Base: NVIDIA CUDA 12.4 with cuDNN 9 (devel needed for basicsr CUDA compilation)
# GPU: Requires NVIDIA Container Toolkit on the host
# Published: docker.io/davidamacey/video-upscaler

ARG CUDA_VERSION=12.4.1
ARG UBUNTU_VERSION=22.04

# ── Stage 1: Builder ──────────────────────────────────────────────────────────
FROM nvidia/cuda:${CUDA_VERSION}-cudnn-devel-ubuntu${UBUNTU_VERSION} AS builder

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# System dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3.11 \
    python3.11-dev \
    python3.11-venv \
    python3-pip \
    build-essential \
    cmake \
    git \
    wget \
    curl \
    libgl1-mesa-glx \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender-dev \
    && rm -rf /var/lib/apt/lists/*

# Make python3.11 the default
RUN update-alternatives --install /usr/bin/python3 python3 /usr/bin/python3.11 1 \
    && update-alternatives --install /usr/bin/python python /usr/bin/python3.11 1 \
    && python3.11 -m pip install --upgrade pip setuptools wheel

WORKDIR /build

# Install PyTorch with CUDA 12.4 support first (large, cached independently)
RUN pip install \
    torch==2.4.1 \
    torchvision==0.19.1 \
    --index-url https://download.pytorch.org/whl/cu124

# Copy and install remaining Python requirements
COPY requirements.txt .
RUN pip install -r requirements.txt


# ── Stage 2: Runtime ──────────────────────────────────────────────────────────
FROM nvidia/cuda:${CUDA_VERSION}-cudnn-runtime-ubuntu${UBUNTU_VERSION} AS runtime

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    # CUDA device selection (override in docker-compose or CLI)
    CUDA_VISIBLE_DEVICES=0 \
    CUDA_DEVICE_ORDER=PCI_BUS_ID \
    # Prevent OpenCV from looking for display
    DISPLAY="" \
    # Weights and working directories
    WEIGHTS_DIR=/weights \
    OUTPUT_DIR=/output \
    TEMP_DIR=/tmp/video-upscaler \
    LOG_DIR=/logs

# Runtime system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3.11 \
    python3.11-venv \
    # ffmpeg with full codec support (includes XviD/MPEG-4 for AVI files)
    ffmpeg \
    # OpenCV runtime dependencies
    libgl1-mesa-glx \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender1 \
    # Utilities
    curl \
    wget \
    && rm -rf /var/lib/apt/lists/*

RUN update-alternatives --install /usr/bin/python3 python3 /usr/bin/python3.11 1 \
    && update-alternatives --install /usr/bin/python python /usr/bin/python3.11 1

# Copy Python packages from builder
COPY --from=builder /usr/local/lib/python3.11 /usr/local/lib/python3.11
COPY --from=builder /usr/local/bin /usr/local/bin

# Fix basicsr compatibility with torchvision >= 0.18 (functional_tensor was removed)
RUN python3 -c "\
import pathlib, re; \
p = pathlib.Path('/usr/local/lib/python3.11/dist-packages/basicsr/data/degradations.py'); \
t = p.read_text(); \
t = t.replace('from torchvision.transforms.functional_tensor import rgb_to_grayscale', \
              'from torchvision.transforms.functional import rgb_to_grayscale'); \
p.write_text(t); \
print('Patched basicsr degradations.py')"

# Create runtime directories
RUN mkdir -p /weights /output /logs /tmp/video-upscaler /app

# Copy application code
WORKDIR /app
COPY . .

# Make scripts executable
RUN chmod +x scripts/*.py process.py batch_process.py

# Create non-root user for running the application
# Note: GPU access requires the user to be in the 'video' group or similar;
# on most NVIDIA Container Toolkit setups, group 'render' and 'video' are needed.
RUN groupadd -r upscaler && useradd -r -g upscaler -s /bin/bash upscaler \
    && chown -R upscaler:upscaler /output /logs /tmp/video-upscaler

# Volumes
# /input      — source NAS (bind-mounted read-only)
# /output     — processed videos (bind-mounted read-write)
# /weights    — model weights (bind-mounted or named volume)
# /logs       — processing logs (bind-mounted)
VOLUME ["/weights", "/output", "/logs"]

# Default: drop into bash for interactive use
# Override in docker-compose or `docker run` with specific command
CMD ["/bin/bash"]

# Health check: verify CUDA is accessible
HEALTHCHECK --interval=60s --timeout=30s --retries=3 \
    CMD python3 -c "import torch; assert torch.cuda.is_available(), 'CUDA not available'" \
    || exit 1

LABEL org.opencontainers.image.title="video-upscaler" \
      org.opencontainers.image.description="GPU-accelerated batch video upscaling pipeline (Real-ESRGAN)" \
      org.opencontainers.image.authors="davidamacey" \
      org.opencontainers.image.source="https://github.com/davidamacey/video-upscaler" \
      org.opencontainers.image.version="0.1.0"
