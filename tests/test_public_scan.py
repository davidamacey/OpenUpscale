"""The hook that keeps private addresses, e-mails and credentials out of a public repository."""

import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / "scripts/hooks/public_repo_scan.py"
# Put together here, so that the hook does not find them in this file.
PRIVATE = "10." + "1.2.3"
EMAIL = "someone" + "@" + "mail.net"
TOKEN = "ghp_" + "a" * 36


def scan(tmp_path: Path, text: str) -> subprocess.CompletedProcess[str]:
    file = tmp_path / "notes.md"
    file.write_text(text)
    return subprocess.run([sys.executable, HOOK, file], check=False, capture_output=True, text=True)


@pytest.mark.parametrize("secret", [PRIVATE, EMAIL, TOKEN])
def test_it_refuses_what_is_private_and_names_the_line(tmp_path: Path, secret: str) -> None:
    done = scan(tmp_path, f"fine\nsee {secret}\n")
    assert done.returncode == 1
    assert "notes.md:2:" in done.stdout


def test_it_takes_public_addresses_and_marked_lines(tmp_path: Path) -> None:
    text = f"127.0.0.1 192.0.2.1 a@example.org\n{PRIVATE}  # public-scan: ok\n"
    assert scan(tmp_path, text).returncode == 0
