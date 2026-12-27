"""The comparison with other tools: the settings that make it fair, and its sums."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "tool_comparison"))
import compare


def value_after(arguments: list[str], flag: str) -> str:
    return arguments[arguments.index(flag) + 1]


def test_video2x_is_given_the_same_weights_scale_and_encoder_settings() -> None:
    made = compare.video2x_arguments("x4plus", "out.mkv")
    assert value_after(made, "--realesrgan-model") == "realesrgan-plus"
    assert value_after(made, "-s") == "4"
    assert value_after(made, "-i") == "input-60.mp4"
    assert value_after(made, "-c") == "hevc_nvenc"
    assert {"preset=p6", "rc=vbr", "cq=20"} <= set(made)
    assert value_after(compare.video2x_arguments("anime", "o.mkv", lossless=True), "-c") == "ffv1"


def test_only_models_that_video2x_ships_are_run_in_it() -> None:
    assert compare.tools_for("anime") == ["ours", "trtvideo-fp16", "video2x"]
    assert compare.tools_for("x2plus") == ["ours", "trtvideo-fp16"]


def test_ffmpeg_metrics_are_read() -> None:
    text = (
        "[Parsed_psnr_4 @ 0x1] PSNR r:41.0 g:42.0 b:40.0 average:40.91 min:39.10 max:44.0\n"
        "[Parsed_ssim_5 @ 0x2] SSIM R:0.98 (17.0) All:0.981234 (17.3)\n"
    )
    assert compare.parse_metrics(text) == {"psnr": 40.91, "min_psnr": 39.1, "ssim": 0.981234}
    with pytest.raises(ValueError, match="no PSNR"):
        compare.parse_metrics("nothing")


def test_the_table_shows_the_median_and_a_tool_that_failed() -> None:
    runs = [{"seconds": s, "fps": f, "frames": 787} for s, f in ((10.0, 78.7), (12.0, 65.6))]
    text = compare.table({"span": {"speed": {"ours": runs, "trtvideo-fp16": [{"error": "no"}]}}})
    assert "| `span` | ours | 787 | 10.0, 12.0 | 72.2 |" in text
    assert "| `span` | trtvideo-fp16 | - | failed | - |" in text
