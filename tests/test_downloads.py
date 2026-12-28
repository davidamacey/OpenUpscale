"""A server that stops sending must end a download, not hang setup."""

import os
import subprocess
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def stalled() -> Iterator[str]:
    """The address of a server that sends the start of a file and then nothing."""
    over = threading.Event()

    class Stall(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Length", "1000000")
            self.end_headers()
            self.wfile.write(b"x" * 1000)
            self.wfile.flush()
            over.wait()

        def log_message(self, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Stall)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    over.set()
    server.shutdown()
    server.server_close()


def run(*command: str, stdin: str = "", **env: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command, input=stdin, capture_output=True, text=True, check=False, timeout=60,
        env=os.environ | {"OPENUPSCALE_STALL_SECONDS": "1"} | env,
    )  # fmt: skip


def test_a_stalled_model_download_ends(stalled: str, tmp_path: Path) -> None:
    manifest = tmp_path / "manifest.tsv"
    manifest.write_text(f"span\tcore\tspan.pth\t{'0' * 64}\t{stalled}/span.pth\tx\t1000000\n")
    started = time.monotonic()
    result = run(
        str(ROOT / "scripts/fetch_models.sh"),
        MODEL_STORE_DIR=str(tmp_path / "store"),
        MODEL_MANIFEST=str(manifest),
    )
    assert result.returncode == 1
    assert "the download did not finish" in result.stderr
    assert (tmp_path / "store/span.pth.part").stat().st_size >= 1000, "the part is kept"
    assert time.monotonic() - started < 50


def test_a_stalled_installer_download_ends(stalled: str, tmp_path: Path) -> None:
    result = run(
        "bash", "-s", "--", "--yes", "--dir", str(tmp_path / "app"),
        stdin=(ROOT / "setup-openupscale.sh").read_text(),
        OPENUPSCALE_RAW_URL=stalled,
    )  # fmt: skip
    assert result.returncode != 0
    assert "could not download" in result.stderr
    assert not (tmp_path / "app").exists()
