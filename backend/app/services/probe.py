"""Read facts about a video with ffprobe."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from app import schemas
from app.services.errors import Invalid

PROBE_TIMEOUT_S = 30


def ffprobe(path: Path, *, formats: str | None = None) -> dict:
    """Formats: the only ones that are opened, by ffmpeg's names."""
    command = [
        "ffprobe", "-v", "error", "-protocol_whitelist", "file",
        *(("-format_whitelist", formats) if formats else ()),
        "-of", "json", "-show_streams", "-show_format", str(path),
    ]  # fmt: skip
    try:
        done = subprocess.run(command, capture_output=True, timeout=PROBE_TIMEOUT_S, check=True)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        raise Invalid(f"cannot read {path.name} as a video") from error
    return json.loads(done.stdout)


def media_info(path: Path, *, formats: str | None = None) -> schemas.MediaInfo:
    data = ffprobe(path, formats=formats)
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video is None:
        raise Invalid(f"no video stream in {path.name}")
    sar = video.get("sample_aspect_ratio", "1:1")
    return schemas.MediaInfo(
        width=video.get("width", 0),
        height=video.get("height", 0),
        sample_aspect_ratio="1:1" if sar in ("0:1", "N/A") else sar,
        duration_s=float(data.get("format", {}).get("duration") or 0),
        video_codec=video.get("codec_name", "unknown"),
        frame_rate=video.get("r_frame_rate", "0/0"),
        audio_codecs=[
            s.get("codec_name", "unknown") for s in streams if s["codec_type"] == "audio"
        ],
    )
