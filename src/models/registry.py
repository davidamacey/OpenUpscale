"""Model registry: download URLs, SHA256 checksums, and metadata.

All URLs point to official releases. Weights are downloaded once and cached
in the weights/ directory.
"""

from __future__ import annotations

from dataclasses import dataclass

GITHUB_ESRGAN = "https://github.com/xinntao/Real-ESRGAN/releases/download"
GITHUB_GFPGAN = "https://github.com/TencentARC/GFPGAN/releases/download"
GITHUB_CODEFORMER = "https://github.com/sczhou/CodeFormer/releases/download"


@dataclass
class ModelSpec:
    name: str
    filename: str
    url: str
    sha256: str  # First 16 chars for quick check; "" = skip verification
    size_mb: float
    phase: int  # Which phase this model belongs to
    description: str


MODEL_SPECS: dict[str, ModelSpec] = {
    # ── Phase 1: Real-ESRGAN ─────────────────────────────────────────────────
    "realesrgan_x4plus": ModelSpec(
        name="realesrgan_x4plus",
        filename="RealESRGAN_x4plus.pth",
        url=f"{GITHUB_ESRGAN}/v0.1.0/RealESRGAN_x4plus.pth",
        sha256="4fa0d38905f75ac06eb49a7951b426670021be3018265fd191d2125df9d682f1",
        size_mb=67.0,
        phase=1,
        description="Real-ESRGAN x4 — general purpose, best for live-action TV",
    ),
    "realesrgan_x4plus_anime": ModelSpec(
        name="realesrgan_x4plus_anime",
        filename="RealESRGAN_x4plus_anime_6B.pth",
        url=f"{GITHUB_ESRGAN}/v0.2.2.4/RealESRGAN_x4plus_anime_6B.pth",
        sha256="f872d837d3c90ed2e05227bed711af5671a6fd1c9f7d7e91c911a61f155e99b9",
        size_mb=18.0,
        phase=1,
        description="Real-ESRGAN x4 — optimized for animation/anime content",
    ),
    "realesrgan_x2plus": ModelSpec(
        name="realesrgan_x2plus",
        filename="RealESRGAN_x2plus.pth",
        url=f"{GITHUB_ESRGAN}/v0.2.1/RealESRGAN_x2plus.pth",
        sha256="49fafd45f8fd7aa8d31ab2a22d14d91ad58c58b0f8e2da8afb8c3d8ef5ccaf2c",
        size_mb=67.0,
        phase=1,
        description="Real-ESRGAN x2 — gentler upscale for higher-resolution sources",
    ),
    "realesrnet_x4plus": ModelSpec(
        name="realesrnet_x4plus",
        filename="RealESRNet_x4plus.pth",
        url=f"{GITHUB_ESRGAN}/v0.1.1/RealESRNet_x4plus.pth",
        sha256="",
        size_mb=67.0,
        phase=1,
        description="RealESRNet x4 — faster but less denoising than RealESRGAN",
    ),
    # ── Phase 3: Face restoration ────────────────────────────────────────────
    "gfpgan_v1.4": ModelSpec(
        name="gfpgan_v1.4",
        filename="GFPGANv1.4.pth",
        url=f"{GITHUB_GFPGAN}/v1.3.4/GFPGANv1.4.pth",
        sha256="e2cd4703ab14f4d01fd1383a8a8b266f9a5833dacee8e6a79d3bf21a1b6be5ad",
        size_mb=348.0,
        phase=3,
        description="GFPGAN v1.4 — fast face restoration, good for SD footage",
    ),
    "codeformer": ModelSpec(
        name="codeformer",
        filename="CodeFormer.pth",
        url=f"{GITHUB_CODEFORMER}/v0.1.0/codeformer.pth",
        sha256="",
        size_mb=370.0,
        phase=3,
        description="CodeFormer — high-fidelity face restoration with fidelity control",
    ),
}

# Convenience grouping by phase
PHASE_MODELS: dict[int, list[str]] = {
    1: ["realesrgan_x4plus", "realesrgan_x4plus_anime", "realesrgan_x2plus"],
    3: ["gfpgan_v1.4", "codeformer"],
}

# Minimum required for Phase 1 operation
PHASE1_REQUIRED = ["realesrgan_x4plus"]
