"""The frontend's web server passes videos on without keeping them: its /tmp is memory, and counts as such."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).parents[1]
CONFIG = (ROOT / "frontend/nginx/nginx.conf").read_text()


def unbuffered() -> list[re.Pattern[str]]:
    """The locations that send an answer on as it comes."""
    blocks = re.findall(r"location ~ (\S+) \{([^}]*)\}", CONFIG)
    return [re.compile(path) for path, body in blocks if "proxy_buffering off;" in body]


def test_every_video_of_the_api_goes_through_unbuffered() -> None:
    paths = json.loads((ROOT / "backend/openapi.json").read_text())["paths"]
    videos = [
        path
        for path, methods in paths.items()
        for method in methods.values()
        if any("video/mp4" in answer.get("content", {}) for answer in method["responses"].values())
    ]
    assert len(videos) >= 4
    assert [path for path in videos if not any(p.search(path) for p in unbuffered())] == []


def test_no_other_answer_is_spooled_either() -> None:
    server = CONFIG[CONFIG.index("server {") : CONFIG.index("location =")]
    assert "proxy_max_temp_file_size 0;" in server
