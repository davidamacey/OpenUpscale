"""Test that all project modules import without errors."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))


def test_utils_logging():
    from src.utils.logging_utils import setup_logging, get_logger
    logger = setup_logging(level="DEBUG", name="test_logger")
    assert logger is not None


def test_utils_gpu():
    from src.utils import gpu
    assert hasattr(gpu, "GPUInfo")
    assert hasattr(gpu, "get_gpu_info")
    assert hasattr(gpu, "select_tile_size")
    assert hasattr(gpu, "setup_cuda_env")


def test_utils_video():
    from src.utils import video
    assert hasattr(video, "probe_video")
    assert hasattr(video, "extract_frames")
    assert hasattr(video, "frames_to_video")
    assert hasattr(video, "get_output_dimensions")


def test_utils_episode_parser():
    from src.utils.episode_parser import parse_episode, discover_episodes, EpisodeInfo
    from pathlib import Path

    # Test pattern 3: "S7E18 - Episode Title.avi"
    ep = parse_episode(Path("S7E18 - Episode Title.avi"))
    assert ep is not None
    assert ep.season == 7
    assert ep.episode == 18
    assert "Episode Title" in ep.title

    # Test pattern 1: "Sample Programme - 101 - Pilot.avi"
    ep = parse_episode(Path("Sample Programme - 101 - Pilot.avi"))
    assert ep is not None
    assert ep.season == 1
    assert ep.episode == 1
    assert "Pilot" in ep.title

    # Test pattern 2: "Sample.Programme.S06E01.DVDRip.XviD-GROUP.avi"
    ep = parse_episode(Path("Sample.Programme.S06E01.DVDRip.XviD-GROUP.avi"))
    assert ep is not None
    assert ep.season == 6
    assert ep.episode == 1

    # Test sort_key
    assert ep.sort_key == (6, 1)


def test_pipeline_base():
    from src.pipeline.base import PipelineStage, Pipeline
    assert PipelineStage is not None
    assert Pipeline is not None


def test_pipeline_preprocessor():
    from src.pipeline.preprocessor import Preprocessor
    cfg = {"preprocessing": {"deblock": True, "denoise": True, "denoise_strength": 3}}
    p = Preprocessor(cfg)
    assert p.enabled
    assert p.deblock
    filter_chain = p._build_filter_chain()
    assert "hqdn3d" in filter_chain
    assert "deblock" in filter_chain


def test_pipeline_upscaler():
    from src.pipeline.upscaler import RealESRGANUpscaler, MODEL_REGISTRY
    assert "realesrgan_x4plus" in MODEL_REGISTRY
    cfg = {"super_resolution": {"model": "realesrgan_x4plus", "scale": 4, "half_precision": True}}
    u = RealESRGANUpscaler(cfg)
    assert u.model_name == "realesrgan_x4plus"
    assert u.scale == 4


def test_pipeline_encoder():
    from src.pipeline.encoder import VideoEncoder
    from pathlib import Path
    cfg = {
        "encoding": {"codec": "libx265", "crf": 18, "preset": "slow"},
        "super_resolution": {"scale": 4},
        "output_resolution": {"target": "1080p", "method": "lanczos"},
    }
    enc = VideoEncoder(
        config=cfg,
        source_video=Path("test.avi"),
        output_path=Path("/tmp/test_out.mkv"),
        source_fps=29.97,
        source_width=640,
        source_height=480,
    )
    assert enc.codec == "libx265"
    assert enc.crf == 18

    # Check the ffmpeg command is built correctly
    cmd = enc._build_ffmpeg_cmd(Path("/tmp/frames"), out_w=1920, out_h=1080)
    assert "ffmpeg" in cmd
    assert "libx265" in cmd
    assert "scale=1920:1080" in " ".join(cmd)


def test_models_registry():
    from src.models.registry import MODEL_SPECS, PHASE_MODELS, PHASE1_REQUIRED
    assert "realesrgan_x4plus" in MODEL_SPECS
    assert 1 in PHASE_MODELS
    assert "realesrgan_x4plus" in PHASE1_REQUIRED


def test_models_manager():
    from src.models.model_manager import ModelManager
    from pathlib import Path
    mm = ModelManager(Path("/tmp/test_weights"))
    assert not mm.is_available("realesrgan_x4plus")
    status = mm.status()
    assert isinstance(status, dict)
    assert "realesrgan_x4plus" in status


def test_batch_tracker():
    from src.batch.tracker import ProgressTracker
    from pathlib import Path
    import tempfile

    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = Path(f.name)

    try:
        tracker = ProgressTracker(db_path)
        tracker.register(Path("/test/S01E01.avi"), season=1, episode=1, show_name="Test Show")
        pending = tracker.get_pending()
        assert len(pending) == 1
        assert pending[0].season == 1

        tracker.mark_processing(Path("/test/S01E01.avi"))
        tracker.mark_done(
            Path("/test/S01E01.avi"),
            output_path=Path("/output/S01E01.mkv"),
            duration_s=120.0,
            frame_count=1800,
        )
        assert len(tracker.get_pending()) == 0
        summary = tracker.summary()
        assert summary.get("done", 0) == 1
    finally:
        db_path.unlink(missing_ok=True)


def test_config_loading():
    from src.config import load_config
    cfg = load_config(preset="fast")
    assert cfg["encoding"]["crf"] == 23
    assert cfg["super_resolution"]["model"] == "realesrgan_x4plus"

    cfg = load_config(preset="quality")
    assert cfg["encoding"]["crf"] == 18
    assert cfg["encoding"]["preset"] == "veryslow"


def test_output_dimensions():
    from src.utils.video import get_output_dimensions

    # 640x480 × 4 = 2560x1920, scaled to 1080p
    w, h = get_output_dimensions(640, 480, 4, "1080p")
    assert w == 1920
    assert h == 1440  # 4:3 aspect, fits within 1920x1080 by height

    # 432x320 × 4 = 1728x1280, scaled to 1080p
    w, h = get_output_dimensions(432, 320, 4, "1080p")
    assert w <= 1920
    assert h <= 1080

    # Native: no downscale
    w, h = get_output_dimensions(640, 480, 4, "native")
    assert w == 2560
    assert h == 1920
