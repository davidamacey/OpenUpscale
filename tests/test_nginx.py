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


def test_every_download_goes_through_unbuffered() -> None:
    for path in ("jobs/1/file", "batches/1/archive"):
        assert any(p.search(f"/api/{path}") for p in unbuffered())
    for path in ("jobs/1/filename", "batches/1", "jobs"):
        assert not any(p.search(f"/api/{path}") for p in unbuffered())


def test_a_part_of_an_upload_is_let_through_and_not_kept() -> None:
    (body,) = re.findall(r"location /api/uploads/files \{([^}]*)\}", CONFIG)
    assert "proxy_request_buffering off;" in body
    allowed = int(re.search(r"client_max_body_size (\d+)m;", body)[1])
    service = (ROOT / "backend/app/services/uploads.py").read_text()
    assert "PART_BYTES = 8 * 2**20\nMAX_PART_BYTES = 2 * PART_BYTES" in service
    assert allowed == 16


def test_no_other_answer_is_spooled_either() -> None:
    server = CONFIG[CONFIG.index("server {") : CONFIG.index("location =")]
    assert "proxy_max_temp_file_size 0;" in server


def test_the_api_is_looked_up_again_when_it_moves() -> None:
    """A recreated container may get another address; nginx without resolve keeps the one from its start.
    https://nginx.org/en/docs/http/ngx_http_upstream_module.html#resolve"""
    name, body = re.search(r"upstream (\S+) \{([^}]*)\}", CONFIG).groups()
    assert "zone " in body
    assert "server openupscale-api:8000 resolve;" in body
    # Docker's own name server: https://docs.docker.com/engine/network/#dns-services
    assert "resolver 127.0.0.11 " in CONFIG
    passed = re.findall(r"proxy_pass http://([^/;]+)", CONFIG)
    assert passed == [name] * 4


def test_a_location_with_headers_of_its_own_still_sends_the_host() -> None:
    """nginx inherits proxy_set_header only into a level that sets none. The api compares a change's Origin with Host, so
    a lost Host refuses every change that passes such a location over plain HTTP.
    https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_set_header"""
    own = [
        body
        for body in re.findall(r"location [^{]+\{([^}]*)\}", CONFIG)
        if "proxy_set_header" in body
    ]
    assert own
    for body in own:
        for header in (
            "Host $http_host",
            "X-Real-IP $remote_addr",
            "X-Forwarded-For $proxy_add_x_forwarded_for",
        ):
            assert f"proxy_set_header {header};" in body
