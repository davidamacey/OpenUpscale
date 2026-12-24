"""Video metadata, frame extraction, and ffmpeg helpers."""

from __future__ import annotations

import json
import logging
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger("upscaler.video")


@dataclass
class VideoInfo:
    path: Path
    width: int
    height: int
    fps: float
    duration_s: float
    frame_count: int
    codec: str
    pixel_format: str
    audio_streams: list[dict] = field(default_factory=list)
    # Display aspect ratio (may differ from SAR for anamorphic sources)
    dar: str = ""
    sar: str = ""  # Sample aspect ratio
    bit_rate_kbps: int = 0

    @property
    def resolution_str(self) -> str:
        return f"{self.width}x{self.height}"

    @property
    def is_anamorphic(self) -> bool:
        """True when sample AR != 1:1 (common in DVD rips)."""
        return bool(self.sar) and self.sar not in ("1:1", "0:1")

    @property
    def file_size_mb(self) -> float:
        return self.path.stat().st_size / (1024 * 1024) if self.path.exists() else 0.0

    def __str__(self) -> str:
        return (
            f"{self.path.name}: {self.resolution_str} @ {self.fps:.3f}fps | "
            f"{self.duration_s/60:.1f}min | {self.frame_count} frames | "
            f"{self.codec} | {self.file_size_mb:.1f} MB"
        )


def probe_video(path: Path | str) -> VideoInfo:
    """Run ffprobe and return parsed VideoInfo."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Video not found: {path}")

    result = subprocess.run(
        [
            "ffprobe",
            "-v", "quiet",
            "-print_format", "json",
            "-show_streams",
            "-show_format",
            str(path),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe failed for {path}: {result.stderr}")

    data = json.loads(result.stdout)
    streams = data.get("streams", [])
    fmt = data.get("format", {})

    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio_streams = [s for s in streams if s.get("codec_type") == "audio"]

    if video_stream is None:
        raise ValueError(f"No video stream found in {path}")

    # Parse FPS (can be fractional like 30000/1001 for 29.97)
    fps = _parse_rational(video_stream.get("r_frame_rate", "25/1"))

    # Frame count: prefer nb_frames, fall back to duration * fps
    nb_frames_str = video_stream.get("nb_frames", "")
    if nb_frames_str and nb_frames_str != "N/A":
        frame_count = int(nb_frames_str)
    else:
        duration = float(fmt.get("duration", video_stream.get("duration", 0)))
        frame_count = int(duration * fps)

    duration_s = float(fmt.get("duration", video_stream.get("duration", 0)))

    bit_rate = int(fmt.get("bit_rate", 0))
    bit_rate_kbps = bit_rate // 1000 if bit_rate else 0

    return VideoInfo(
        path=path,
        width=int(video_stream.get("width", 0)),
        height=int(video_stream.get("height", 0)),
        fps=fps,
        duration_s=duration_s,
        frame_count=frame_count,
        codec=video_stream.get("codec_name", "unknown"),
        pixel_format=video_stream.get("pix_fmt", "unknown"),
        audio_streams=audio_streams,
        dar=video_stream.get("display_aspect_ratio", ""),
        sar=video_stream.get("sample_aspect_ratio", ""),
        bit_rate_kbps=bit_rate_kbps,
    )


def _parse_rational(rat_str: str) -> float:
    """Parse ffprobe rational string like '30000/1001' → float."""
    try:
        if "/" in rat_str:
            num, den = rat_str.split("/")
            return float(num) / float(den)
        return float(rat_str)
    except (ValueError, ZeroDivisionError):
        return 25.0


def extract_frames(
    video_path: Path,
    output_dir: Path,
    *,
    start_frame: int = 0,
    end_frame: int | None = None,
    quality: int = 2,  # ffmpeg -q:v scale (1=best, 31=worst) for MJPEG; unused for PNG
    format: str = "png",
    progress_callback: "callable | None" = None,
) -> int:
    """Extract video frames to output_dir as sequentially numbered images.

    Args:
        video_path: Source video file.
        output_dir: Directory to write frames into.
        start_frame: First frame index (0-based).
        end_frame: Last frame index (exclusive). None = all frames.
        quality: PNG compression level (0-9, lower = faster write, larger file).
        format: Output image format ('png' recommended for lossless).
        progress_callback: Optional callable(frame_num, total_frames).

    Returns:
        Number of frames extracted.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    pattern = output_dir / f"frame_%08d.{format}"

    cmd = ["ffmpeg", "-y", "-loglevel", "error"]

    if start_frame > 0:
        # Seek by frame number; use -vf select for accurate frame selection
        info = probe_video(video_path)
        start_sec = start_frame / info.fps
        cmd += ["-ss", f"{start_sec:.6f}"]

    cmd += ["-i", str(video_path)]

    # Video filter: select frame range if end_frame specified
    filters = []
    if start_frame > 0 or end_frame is not None:
        if end_frame is not None:
            filters.append(f"select='between(n\\,{start_frame}\\,{end_frame - 1})'")
        else:
            filters.append(f"select='gte(n\\,{start_frame})'")
        filters.append("setpts=PTS-STARTPTS")  # Reset timestamps

    if format == "png":
        filters.append(f"deflate={quality}")  # PNG compression

    if filters:
        cmd += ["-vf", ",".join(filters)]

    if format == "png":
        cmd += ["-pix_fmt", "rgb24"]
    elif format in ("jpg", "jpeg"):
        cmd += ["-q:v", "2"]  # MJPEG quality

    cmd.append(str(pattern))

    logger.debug("Extracting frames: %s", " ".join(cmd))
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    _, stderr = proc.communicate()

    if proc.returncode != 0:
        raise RuntimeError(f"Frame extraction failed: {stderr}")

    frames = sorted(output_dir.glob(f"frame_*.{format}"))
    extracted = len(frames)
    logger.debug("Extracted %d frames to %s", extracted, output_dir)
    return extracted


def get_output_dimensions(
    source_width: int,
    source_height: int,
    scale_factor: int,
    target: str,
) -> tuple[int, int]:
    """Calculate final output dimensions after SR and downscale to target.

    Args:
        source_width: Input video width.
        source_height: Input video height.
        scale_factor: SR scale factor (e.g. 4).
        target: Target resolution string: '1080p', '4k', or 'native'.

    Returns:
        (output_width, output_height) tuple, both divisible by 2.
    """
    sr_w = source_width * scale_factor
    sr_h = source_height * scale_factor

    if target == "native":
        return _make_even(sr_w), _make_even(sr_h)

    targets = {
        "1080p": (1920, 1080),
        "720p": (1280, 720),
        "4k": (3840, 2160),
        "2160p": (3840, 2160),
    }

    if target not in targets:
        logger.warning("Unknown target '%s', using native SR output", target)
        return _make_even(sr_w), _make_even(sr_h)

    target_w, target_h = targets[target]

    # Scale to fit within target, preserving aspect ratio
    ratio = min(target_w / sr_w, target_h / sr_h)
    out_w = _make_even(int(sr_w * ratio))
    out_h = _make_even(int(sr_h * ratio))

    return out_w, out_h


def _make_even(n: int) -> int:
    """Round up to nearest even number (required for most video codecs)."""
    return n if n % 2 == 0 else n + 1


def frames_to_video(
    frames_dir: Path,
    output_path: Path,
    *,
    fps: float,
    audio_source: Path | None = None,
    audio_track_index: int = 0,
    codec: str = "libx265",
    crf: int = 18,
    preset: str = "slow",
    pixel_format: str = "yuv420p",
    output_width: int | None = None,
    output_height: int | None = None,
    frame_pattern: str = "frame_%08d.png",
) -> None:
    """Reassemble frames into a video file with audio.

    Args:
        frames_dir: Directory containing sequentially numbered frame files.
        output_path: Output video file path.
        fps: Frame rate for output video.
        audio_source: Video file to copy audio from. None = no audio.
        audio_track_index: Which audio track to copy from audio_source.
        codec: Video codec (libx265, libx264, etc.).
        crf: Constant Rate Factor (lower = better quality).
        preset: ffmpeg encoding preset (ultrafast → veryslow).
        pixel_format: Output pixel format.
        output_width: Optional rescale width (applied during encode).
        output_height: Optional rescale height (applied during encode).
        frame_pattern: Frame filename pattern for ffmpeg input.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)

    cmd = [
        "ffmpeg", "-y",
        "-framerate", str(fps),
        "-i", str(frames_dir / frame_pattern),
    ]

    if audio_source is not None:
        cmd += ["-i", str(audio_source)]

    # Video encoding options
    vf_parts = []
    if output_width and output_height:
        vf_parts.append(f"scale={output_width}:{output_height}:flags=lanczos")

    if vf_parts:
        cmd += ["-vf", ",".join(vf_parts)]

    cmd += [
        "-c:v", codec,
        "-crf", str(crf),
        "-preset", preset,
        "-pix_fmt", pixel_format,
    ]

    if codec == "libx265":
        cmd += ["-tag:v", "hvc1"]  # Better QuickTime/Apple compatibility

    if audio_source is not None:
        cmd += [
            "-map", "0:v:0",
            f"-map", f"1:a:{audio_track_index}",
            "-c:a", "copy",
        ]
    else:
        cmd += ["-an"]

    cmd.append(str(output_path))

    logger.info("Encoding video: %s → %s", frames_dir, output_path.name)
    logger.debug("ffmpeg cmd: %s", " ".join(cmd))

    result = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg encoding failed:\n{result.stderr[-2000:]}")

    logger.info("Encoded: %s (%.1f MB)", output_path.name, output_path.stat().st_size / 1e6)
