"""Adding a model of one's own, up to the point where a card is needed: tests/gpu/test_own_engine.py goes on."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "runner"))
import add_model
import upscale_frames
import weights

ABOUT = ("CC-BY-4.0", "https://example.org/mine")
FOUND = {"architecture": "SPAN", "scale": 2, "fps": 30.0, "cost": "light"}


@pytest.fixture
def model(tmp_path: Path) -> Path:
    path = tmp_path / "mine.safetensors"
    path.write_bytes(b"weights")
    return path


@pytest.fixture
def store(tmp_path: Path) -> Path:
    (tmp_path / "own").mkdir()
    return tmp_path / "own"


@pytest.fixture
def works(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(add_model, "try_out", lambda _file, _media: dict(FOUND))


def cli(tmp_path: Path, *args: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [ROOT / "openupscale.sh", *map(str, args)], capture_output=True, text=True, check=False,
        timeout=30, env={**os.environ, "MODEL_STORE_DIR": str(tmp_path)},
    )  # fmt: skip


def test_a_model_that_works_is_kept_with_what_is_known_of_it(model, store, works):
    assert add_model.add(model, store, "Mine 2x!", *ABOUT) == "own-mine-2x"
    assert sorted(path.name for path in store.iterdir()) == [
        "own-mine-2x.json", "own-mine-2x.safetensors",
    ]  # fmt: skip
    about = json.loads((store / "own-mine-2x.json").read_text())
    assert (about["name"], about["size_bytes"], about["scale"]) == ("Mine 2x!", 7, 2)
    assert weights.own_file(store.parent, "own-mine-2x").read_bytes() == b"weights"


def test_a_model_that_fails_leaves_nothing(model, store, monkeypatch):
    def fail(_file: Path, _media: str) -> dict:
        raise add_model.Refused("it did not make a proper picture")

    monkeypatch.setattr(add_model, "try_out", fail)
    with pytest.raises(add_model.Refused, match="proper picture"):
        add_model.add(model, store, "Mine", *ABOUT)
    assert list(store.iterdir()) == []


def test_a_model_is_never_replaced(model, store, works):
    add_model.add(model, store, "Mine", *ABOUT)
    model.write_bytes(b"others")
    with pytest.raises(add_model.Refused, match="already"):
        add_model.add(model, store, "mine", *ABOUT)
    assert (store / "own-mine.safetensors").read_bytes() == b"weights"


def test_a_long_name_gives_an_id_that_the_database_can_hold(model, store, works):
    engine = add_model.add(model, store, "A very long name of twenty-eight and more", *ABOUT)
    assert engine == "own-a-very-long-name-of-twenty-e"
    assert len(engine) <= 32


def test_a_file_that_is_too_large_or_a_pickle_is_refused(model, store, works, monkeypatch):
    with pytest.raises(add_model.Refused, match="only .safetensors"):
        add_model.add(model.rename(model.with_suffix(".pth")), store, "Mine", *ABOUT)
    model.write_bytes(b"weights")
    monkeypatch.setattr(add_model, "MAX_BYTES", 6)
    with pytest.raises(add_model.Refused, match="larger"):
        add_model.add(model, store, "Mine", *ABOUT)
    assert list(store.iterdir()) == []


@pytest.mark.parametrize(
    ("name", "source"),
    [("../..", ABOUT[1]), ("a\nb", ABOUT[1]), ("x" * 61, ABOUT[1]), ("", ABOUT[1]),
     ("Mine", "javascript:alert(1)"), ("Mine", "https://a.org/ b")],
)  # fmt: skip
def test_a_wrong_name_or_source_is_refused(model, store, works, name, source):
    with pytest.raises(add_model.Refused):
        add_model.add(model, store, name, ABOUT[0], source)
    assert list(store.iterdir()) == []


@pytest.mark.parametrize("engine", ["own-../x", "own-", "own-a/b", "own-a.pth", "span\n"])
def test_the_runner_takes_no_path_for_a_model(engine):
    with pytest.raises(ValueError, match="not the id"):
        weights.own_file(Path("/models"), engine)
    with pytest.raises(upscale_frames.argparse.ArgumentTypeError):
        upscale_frames.engine(engine)


def test_the_command_line_takes_an_added_model_and_no_other(tmp_path, model, store, works):
    add_model.add(model, store, "Mine", *ABOUT)
    for engine, said in (("own-mine", "no such file"), ("own-other", "unknown model"),
                         ("own-../own/own-mine", "unknown model")):  # fmt: skip
        done = cli(tmp_path, "upscale", tmp_path / "none.mkv", "--model", engine)
        assert said in done.stderr, engine


@pytest.mark.parametrize(
    ("name", "suffix", "said"),
    [("Mine", ".pth", "only .safetensors"), ("", ".safetensors", "needs --name"),
     ("span liveaction", ".safetensors", "built-in")],
)  # fmt: skip
def test_the_command_line_refuses_before_it_starts_a_container(tmp_path, model, name, suffix, said):
    file = model.rename(model.with_suffix(suffix))
    done = cli(tmp_path, "add-model", file, "--name", name, "--licence", "MIT",
               "--source", ABOUT[1])  # fmt: skip
    assert done.returncode == 1
    assert said in done.stderr


def test_a_model_is_for_videos_unless_the_owner_says_otherwise(model, store, works):
    for name, given, kept in (("One", (), ["video"]), ("Two", ("photo",), ["photo"]),
                              ("Three", ("both",), ["video", "photo"])):  # fmt: skip
        engine = add_model.add(model, store, name, *ABOUT, *given)
        assert json.loads((store / f"{engine}.json").read_text())["media"] == kept


def test_the_command_line_takes_no_unknown_medium(tmp_path, model):
    about = ("--name", "Mine", "--licence", "MIT", "--source", ABOUT[1])
    done = cli(tmp_path, "add-model", model, *about, "--media", "sound")
    assert (done.returncode, "video, photo or both" in done.stderr) == (1, True)


def test_a_model_for_photos_only_is_refused_for_a_video(tmp_path, model, store, works):
    add_model.add(model, store, "Mine", *ABOUT, "photo")
    done = cli(tmp_path, "upscale", tmp_path / "none.mkv", "--model", "own-mine")
    assert "own-mine is for photos only" in done.stderr
