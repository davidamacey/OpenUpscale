"""Reading photos in another program: what a damaged or slow one does to the rest."""

import json
import sys

import pytest
from app.config import REPO_ROOT
from app.services import photo_files
from app.services.errors import Invalid, Unavailable
from PIL import Image

STAND_IN = """
import json, os, sys, time
for line in sys.stdin:
    name = os.path.basename(json.loads(line)["source"])
    if name == "crash": os._exit(134)
    if name == "slow": time.sleep(60)
    if name == "no": print(json.dumps({"refused": "why"}), flush=True); continue
    print(json.dumps({"width": 3, "height": 2, "size_bytes": 1, "format": "png", "bits": 8, "colour": "sRGB",
                      "alpha": False, "notes": []}), flush=True)
"""


@pytest.fixture
def stand_in(tmp_path, monkeypatch):
    """photos/look.py that does what the name of a photo says."""
    (tmp_path / "code/photos").mkdir(parents=True)
    (tmp_path / "code/photos/__init__.py").touch()
    (tmp_path / "code/photos/look.py").write_text(STAND_IN)
    monkeypatch.setattr(photo_files, "REPO_ROOT", tmp_path / "code")


def test_one_that_crashes_the_program_is_refused_and_the_rest_are_read(
    settings, tmp_path, stand_in
):
    names = ["a", "crash", "no", "crash", "b"]
    found = photo_files.facts_of(settings, [tmp_path / name for name in names])
    said = [one if isinstance(one, str) else one.pixels for one in found]
    assert said == [6, photo_files.UNREADABLE, "why", photo_files.UNREADABLE, 6]


def test_what_was_read_in_time_is_kept(settings, tmp_path, stand_in):
    found = photo_files.facts_of(
        settings, [tmp_path / name for name in ("a", "b", "slow", "c")], within_s=1.5
    )
    assert [one.pixels for one in found] == [6, 6]
    assert list(settings.work_dir.glob("look-*")) == []


def test_only_so_many_at_once(settings, tmp_path, monkeypatch):
    monkeypatch.setattr(photo_files, "WAIT_TIMEOUT_S", 0.01)
    (tmp_path / "a.png").touch()
    with photo_files._slot(), photo_files._slot(), pytest.raises(Unavailable):
        photo_files.facts(settings, tmp_path / "a.png")


def test_a_photo_and_a_part_of_it(settings, tmp_path):
    photo, target = tmp_path / "a.png", tmp_path / "b.webp"
    Image.new("RGB", (30, 20), "red").save(photo)
    assert photo_files.facts(settings, photo).model_dump(include={"width", "height", "bits"}) == {
        "width": 30, "height": 20, "bits": 8,
    }  # fmt: skip
    photo_files.draw(settings, photo, target, area=(10, 5, 20, 15))
    with Image.open(target) as shown:
        assert shown.size == (20, 15)
    with pytest.raises(Invalid, match="not inside"):
        photo_files.draw(settings, photo, target, area=(20, 5, 20, 15))
    photo.write_text(json.dumps({}))
    with pytest.raises(Invalid, match=r"a\.png is not taken"):
        photo_files.facts(settings, photo)


def test_the_program_that_is_run_is_the_one_of_this_repository():
    assert (REPO_ROOT / "photos/look.py").is_file()
    assert str(REPO_ROOT) in sys.path
