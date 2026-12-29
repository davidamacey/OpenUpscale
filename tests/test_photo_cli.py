"""`openupscale.sh photo` and the programs under it, with stand-ins for the models. No GPU, Docker or torch."""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "openupscale.sh"
PROGRAM = ROOT / "runner" / "upscale_photos.py"
sys.path[:0] = [str(ROOT), str(ROOT / "runner"), str(ROOT / "tests" / "photos")]
import make
import photo_jobs

from photos import formats, metadata

# Loaded by every Python below this test, before anything else. The top left pixel of a photo says what happens to it.
STAND_IN = """
import os, signal, sys, time, types

class Model:
    tile, margin = 64, 8
    def __init__(self, name):
        self.name, self.scale = name, 1 if name in ("dejpg", "scunet") else 4
    def __call__(self, rgb, scale, exact):
        marks = {tuple(row) for row in (rgb[:20, :20] * 255).round().astype(int).reshape(-1, rgb.shape[2]).tolist()}
        note(f"run {self.name} {scale}")
        if (1, 2, 3) in marks: os.kill(os.getpid(), signal.SIGSEGV)
        if (4, 5, 6) in marks: time.sleep(60)
        if (7, 8, 9) in marks: raise sys.modules["tiles"].NoRoom("the card is full")
        if (10, 11, 12) in marks: raise RuntimeError("CUDA error: an illegal memory access was encountered")
        if (13, 14, 15) in marks and not os.path.exists(os.environ["STAND_IN_LOG"] + ".once"):
            open(os.environ["STAND_IN_LOG"] + ".once", "w").close()
            os.kill(os.getpid(), signal.SIGSEGV)
        if (16, 17, 18) in marks: raise RuntimeError("the model is odd")
        time.sleep(float(os.environ.get("STAND_IN_TAKES", "0")))
        return rgb.repeat(scale, 0).repeat(scale, 1)

def note(line):
    with open(os.environ["STAND_IN_LOG"], "a") as file:
        file.write(line + "\\n")

def photo_model(name, models, catalogue):
    note(f"load {name} {models} {catalogue}")
    if name not in ("x4plus", "webphoto", "lanczos", "dejpg", "scunet"):
        raise ValueError(f"not a model for photos: {name}")
    return Model(name)

def hold_to(gigabytes):
    note("start")
    if os.environ.get("STAND_IN_BROKEN") == "hangs": time.sleep(60)
    if os.environ.get("STAND_IN_BROKEN"): raise RuntimeError("no card")

sys.modules["photo_models"] = types.SimpleNamespace(photo_model=photo_model, hold_to=hold_to)
"""
# Only until lane/photo-tiles is merged, whose tiles.py these tests then use: remove it with that merge.
TILES = """
from dataclasses import replace

class NoRoom(RuntimeError): pass

def enlarge(photo, chain, scale, stop):
    stop()
    rgb = photo.pixels / 255
    try:
        for model in chain[:-1]: rgb = model(rgb, 1, False)
        rgb = chain[-1](rgb, scale, False)
    except NoRoom as error:
        raise NoRoom(f"not even a small tile fits the card: {error}") from error
    return replace(photo, pixels=(rgb * 255).round().astype("uint8"))
"""
CRASHES, HANGS, NO_ROOM, CARD_FAULT, CRASHES_ONCE, ODD = (
    (1, 2, 3), (4, 5, 6), (7, 8, 9), (10, 11, 12), (13, 14, 15), (16, 17, 18),
)  # fmt: skip


class Bench:
    """A folder with photos, and the command on it."""

    def __init__(self, tmp: Path) -> None:
        self.source, self.out, self.log = tmp / "in", tmp / "out", tmp / "log"
        self.source.mkdir()
        (tmp / "stand-in").mkdir()
        (tmp / "stand-in" / "sitecustomize.py").write_text(STAND_IN)
        if not (ROOT / "runner" / "tiles.py").exists():
            (tmp / "stand-in" / "tiles.py").write_text(TILES)
        self.env = {
            **os.environ,
            "PYTHONPATH": str(tmp / "stand-in"),
            "STAND_IN_LOG": str(self.log),
            "MODEL_STORE_DIR": str(tmp / "models"),
            **{f"MEDIA_{name}": "" for name in ("TV", "MOVIES", "HOME", "PICTURES")},
        }

    def photo(self, name: str, mark: tuple[int, int, int] | None = None, size: int = 40) -> Path:
        path = self.source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        ramp = np.linspace(40, 200, size, dtype=np.uint8)
        pixels = np.stack([np.tile(ramp, (size, 1)), np.tile(ramp[:, None], (1, size)),
                           np.full((size, size), len(name), np.uint8)], 2)  # fmt: skip
        if mark:
            pixels[0, 0] = mark
        Image.fromarray(pixels).save(path)
        return path

    def run(self, *args: object, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(SCRIPT), "photo", *map(str, args)], env={**self.env, **env}, capture_output=True,
            text=True, check=False, timeout=120,
        )  # fmt: skip

    def folder(self, *args: object, **env: str) -> subprocess.CompletedProcess[str]:
        return self.run(self.source, "-o", self.out, *args, **env)

    def made(self) -> list[str]:
        """Every file below the output folder, hidden ones too."""
        return sorted(str(p.relative_to(self.out)) for p in self.out.rglob("*") if p.is_file())

    def said(self, what: str) -> list[str]:
        lines = self.log.read_text().splitlines() if self.log.exists() else []
        return [line for line in lines if line.startswith(what)]


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return Bench(tmp_path)


def test_a_folder_keeps_its_structure_and_one_model_does_all(bench: Bench) -> None:
    for name in ("a.png", "sub/b.jpg", "sub/deep er/c.tif"):
        bench.photo(name)
    (bench.source / "notes.txt").write_text("no photo")
    before = {p: p.read_bytes() for p in bench.source.rglob("*") if p.is_file()}
    result = bench.folder()
    assert result.returncode == 0, result.stderr
    assert bench.made() == ["a.2x.x4plus.png", "sub/b.2x.x4plus.jpg", "sub/deep er/c.2x.x4plus.tif"]
    with Image.open(bench.out / "a.2x.x4plus.png") as image:
        assert image.size == (80, 80)
    assert "3 done, 0 there already, 0 failed" in result.stdout
    assert "1 files that are not photos are left out" in result.stdout
    assert len(bench.said("load")) == len(bench.said("start")) == 1
    assert {p: p.read_bytes() for p in bench.source.rglob("*") if p.is_file()} == before


def test_a_rerun_makes_only_what_is_missing(bench: Bench) -> None:
    bench.photo("a.png")
    assert bench.folder().returncode == 0
    first = (bench.out / "a.2x.x4plus.png").stat().st_mtime_ns
    bench.photo("b.png")
    result = bench.folder()
    assert result.returncode == 0, result.stderr
    assert "skip (already done): a.2x.x4plus.png" in result.stdout
    assert "1 done, 1 there already" in result.stdout
    assert (bench.out / "a.2x.x4plus.png").stat().st_mtime_ns == first
    bench.log.unlink()
    assert bench.folder().returncode == 0
    assert bench.said("start") == [], "nothing is loaded when nothing is left to do"


def test_a_result_with_other_settings_or_of_another_photo_is_named(bench: Bench) -> None:
    photo = bench.photo("a.jpg")
    assert bench.folder("--quality", "80").returncode == 0
    result = bench.folder("--clean", "jpeg")
    assert result.returncode == 0
    assert "made with other settings (clean no, location yes, quality 80)" in result.stdout
    photo.unlink()
    bench.photo("a.jpg", size=60)
    result = bench.folder("--quality", "80")
    assert result.returncode == 1
    assert "was made from another photo" in result.stderr


def test_one_bad_file_among_ten_stops_nothing(bench: Bench) -> None:
    for number in range(9):
        bench.photo(f"{number}.png")
    (bench.source / "bad.jpg").write_text("text")
    result = bench.folder()
    assert result.returncode == 1
    assert len(bench.made()) == 9
    assert "1 of 10 photos failed" in result.stderr
    assert f"{bench.source}/bad.jpg: it is not a picture" in result.stderr.splitlines()[-1]


def test_a_photo_that_kills_the_program_fails_and_the_others_do_not(bench: Bench) -> None:
    for number in range(9):
        bench.photo(f"{number}.png", CRASHES if number == 3 else None)
    result = bench.folder()
    assert result.returncode == 1
    assert [name[0] for name in bench.made()] == ["0", "1", "2", "4", "5", "6", "7", "8"]
    assert "3.png: it ended the program that enlarges photos, twice" in result.stderr
    # Once with others, once alone, and once more for those after it.
    assert len(bench.said("start")) == 3


def test_a_photo_that_kills_it_only_once_is_done(bench: Bench) -> None:
    bench.photo("a.png", CRASHES_ONCE)
    bench.photo("b.png")
    result = bench.folder()
    assert result.returncode == 0, result.stderr
    assert bench.made() == ["a.2x.x4plus.png", "b.2x.x4plus.png"]


def test_after_a_fault_of_the_card_the_program_begins_again(bench: Bench) -> None:
    bench.photo("a.png", CARD_FAULT)
    bench.photo("b.png")
    result = bench.folder()
    assert result.returncode == 1
    assert bench.made() == ["b.2x.x4plus.png"]
    assert len(bench.said("start")) > 1


@pytest.mark.parametrize(("mark", "why"), [(NO_ROOM, "tile"), (ODD, "the model is odd")])
def test_what_a_model_cannot_do_is_said(bench: Bench, mark: tuple[int, int, int], why: str) -> None:
    bench.photo("a.png", mark)
    bench.photo("b.png")
    result = bench.folder()
    assert result.returncode == 1
    assert why in result.stderr.splitlines()[-1]
    assert bench.made() == ["b.2x.x4plus.png"]
    assert len(bench.said("start")) == 1


def test_a_card_that_does_not_work_is_said_once_and_ends_the_run(bench: Bench) -> None:
    for number in range(4):
        bench.photo(f"{number}.png")
    result = bench.folder(STAND_IN_BROKEN="1")
    assert result.returncode == 1
    assert "does not start" in result.stderr
    assert len(bench.said("start")) == 2
    assert bench.made() == []


def test_photos_that_differ_only_in_their_extension_both_get_a_result(bench: Bench) -> None:
    for name in ("a.jpg", "a.png", "b.png", "c.jpg"):
        bench.photo(name)
    (bench.source / "c.cr2").write_text("a RAW file beside its JPEG")
    names = ["a.jpg.2x.x4plus.jpg", "a.png.2x.x4plus.png", "b.2x.x4plus.png", "c.2x.x4plus.jpg"]
    result = bench.folder()
    assert bench.made() == names
    assert "c.cr2: RAW pictures are not developed here" in result.stderr
    # The name is the same when only one of them is asked for.
    result = bench.run(bench.source / "a.jpg", "-o", bench.out)
    assert "skip (already done): a.jpg.2x.x4plus.jpg" in result.stdout


def test_two_folders_with_the_same_name_in_them(bench: Bench) -> None:
    one, two = bench.photo("one/a.png"), bench.photo("two/a.png")
    result = bench.run(one, two, one, "-o", bench.out)
    assert result.returncode == 1
    assert f"{two}: another photo of this run gets the same name" in result.stderr
    assert "1 done" in result.stdout


def test_the_options_reach_the_result(bench: Bench) -> None:
    make.camera_jpeg(bench.source / "a.jpg")
    result = bench.folder("--scale", 4, "--engine", "webphoto", "--clean", "noise", "--format", "png",
                          "--no-location")  # fmt: skip
    assert result.returncode == 0, result.stderr
    made = bench.out / "a.4x.webphoto.png"
    done = metadata.enhancement_of(made)
    assert done
    assert (done.model, done.scale, done.version) == (
        "webphoto",
        4,
        (ROOT / "VERSION").read_text().strip(),
    )
    assert done.settings.startswith("clean=noise; location=no; source=")
    assert [line.split()[1] for line in bench.said("load")] == ["scunet", "webphoto"]
    tags = metadata._read(made)
    assert not [name for name in tags if "GPS" in name]
    assert "note: " in result.stdout
    assert "gain map was left out" in result.stdout


def test_a_heic_becomes_a_jpeg_and_is_found_again(bench: Bench) -> None:
    make.heic_nclx(bench.source / "a.heic", 12, 13)
    assert bench.folder().returncode == 0
    assert bench.made() == ["a.2x.x4plus.jpg"]
    assert "1 there already" in bench.folder().stdout


def test_odd_names(bench: Bench) -> None:
    names = ["-n.png", "a'b\"c.png", "line\nbreak.png", "%d {x}.png", "a,b:c.png", "é\udcff.png"]
    for name in names:
        os.rename(bench.photo("x.png"), os.fsencode(bench.source) + b"/" + os.fsencode(name))
    result = subprocess.run(
        [SCRIPT, "photo", bench.source, "-o", bench.out],
        env=bench.env,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert bench.made() == sorted(f"{name.removesuffix('.png')}.2x.x4plus.png" for name in names)
    assert b"done in" in result.stdout
    assert b"line?break.2x.x4plus.png" in result.stdout


def test_a_name_that_would_be_too_long_fails_before_the_model_runs(bench: Bench) -> None:
    bench.photo("n" * 250 + ".png")
    result = bench.folder()
    assert result.returncode == 1
    assert "longer than 255 bytes" in result.stderr
    assert bench.said("run") == []


def test_nothing_is_written_into_a_folder_that_is_read(bench: Bench) -> None:
    photo = bench.photo("sub/a.png")
    for args in (
        (bench.source, "-o", bench.source / "new"),
        (photo, "-o", photo.parent),
        (bench.photo("other/b.png"), bench.source / "sub", "-o", bench.source / "sub"),
    ):
        result = bench.run(*args)
        assert result.returncode == 1
        assert "output folder must not be" in result.stderr
    result = bench.run(photo, "-o", bench.source / "sub2", MEDIA_PICTURES=str(bench.source))
    assert "must not be inside a media folder" in result.stderr
    assert sorted(p.name for p in bench.source.rglob("*")) == ["a.png", "b.png", "other", "sub"]


def test_a_dry_run_changes_nothing(bench: Bench) -> None:
    bench.photo("sub/a.png")
    result = bench.folder("--dry-run")
    assert result.returncode == 0, result.stderr
    assert f"plan: {bench.source}/sub/a.png -> sub/a.2x.x4plus" in result.stdout
    assert not bench.out.exists()
    assert not bench.log.exists()


@pytest.mark.parametrize(
    ("args", "why"),
    [
        (["--scale", "3"], "--scale must be"),
        (["--clean", "grain"], "--clean must be"),
        (["--format", "webp"], "--format must be"),
        (["--quality", "101"], "--quality must be"),
        (["--engine", "../x"], "unknown model"),
        (["--height", "720"], "unknown option"),
        (["--scale"], "needs a value"),
    ],
)
def test_wrong_options_are_refused(bench: Bench, args: list[str], why: str) -> None:
    bench.photo("a.png")
    result = bench.folder(*args)
    assert result.returncode == 1
    assert why in result.stderr


def test_a_model_that_is_not_for_photos_is_named(bench: Bench) -> None:
    bench.photo("a.png")
    result = bench.folder("--engine", "vsr")
    assert result.returncode == 1
    assert "not a model for photos: vsr" in result.stderr


def test_each_command_names_the_other(bench: Bench) -> None:
    video = bench.source / "a.mkv"
    video.write_text("x")
    assert "use ./openupscale.sh upscale" in bench.run(video, "-o", bench.out).stderr
    assert "for videos: ./openupscale.sh upscale" in bench.folder().stderr
    photo = bench.photo("b.png")
    result = subprocess.run([SCRIPT, "upscale", photo, "-o", bench.out], env=bench.env,
                            capture_output=True, text=True, check=False)  # fmt: skip
    assert "is a photo: use ./openupscale.sh photo" in result.stderr


def test_the_shell_knows_the_extensions_and_the_default_of_the_package() -> None:
    text = (ROOT / "scripts/photos.sh").read_text()
    listed = "".join(re.findall(r"^PHOTO_RE\+?='([^']+)'", text, re.MULTILINE))
    suffixes = {f".{name}" for name in re.findall(r"[a-z0-9]+", listed)}
    assert suffixes == formats.PHOTO_EXTENSIONS | formats.REFUSED_EXTENSIONS
    shown = subprocess.run(
        [SCRIPT, "help", "photo"], capture_output=True, text=True, check=True
    ).stdout
    assert f"{formats.DEFAULT_PHOTO_ENGINE} (default)" in shown


def test_ctrl_c_leaves_no_part_of_a_result(bench: Bench) -> None:
    for number in range(4):
        bench.photo(f"{number}.png")
    child = subprocess.Popen([SCRIPT, "photo", bench.source, "-o", bench.out], start_new_session=True,
                             env={**bench.env, "STAND_IN_TAKES": "1"}, stdout=subprocess.DEVNULL)  # fmt: skip
    wait_for(lambda: bench.said("run"))
    os.killpg(child.pid, signal.SIGINT)
    assert child.wait(20) == 130
    assert all(re.fullmatch(r"\d\.2x\.x4plus\.png", name) for name in bench.made())
    assert len(bench.made()) < 4
    assert not list(bench.out.glob(".*"))


def test_the_same_run_twice_at_once_is_refused(bench: Bench) -> None:
    bench.photo("a.png")
    first = subprocess.Popen([SCRIPT, "photo", bench.source, "-o", bench.out], stdout=subprocess.DEVNULL,
                             env={**bench.env, "STAND_IN_TAKES": "2"})  # fmt: skip
    wait_for(lambda: bench.said("run"))
    assert "another run is doing the same" in bench.folder().stderr
    assert first.wait(30) == 0
    assert bench.made() == ["a.2x.x4plus.png"]


def wait_for(what, seconds: float = 30) -> None:
    end = time.monotonic() + seconds
    while not what():
        assert time.monotonic() < end, "it did not happen"
        time.sleep(0.05)


# Stands in for docker: checks how it is called, and runs the program here with the paths of this machine.
FAKE_DOCKER = f"""#!{sys.executable}
import csv, json, os, sys
args = sys.argv[1:]
if args[0] == "image": sys.exit()
mounts = {{}}
for at, arg in enumerate(args):
    if arg == "--mount":
        row = next(csv.reader([args[at + 1]]))
        fields = dict(part.split("=", 1) for part in row if "=" in part)
        mounts[fields["dst"]] = (fields["src"], "readonly" in row)
json.dump({{"args": args, "mounts": mounts}}, open(os.environ["DOCKER_LOG"], "w"))
def here(text):
    for inside, (outside, _) in mounts.items():
        if text == inside or text.startswith(inside + "/"): return outside + text[len(inside):]
    return text
rest = [here(arg) for arg in args[args.index("/app/upscale_photos.py") + 1:]]
listed = rest[rest.index("--list") + 1]
texts = open(listed, errors="surrogateescape").read().split("\\0")
open(listed, "w", errors="surrogateescape").write("\\0".join(map(here, texts)))
os.execv(sys.executable, [sys.executable, {str(PROGRAM)!r}, *rest])
"""


def test_in_docker_the_photos_are_read_only_and_links_are_followed(
    bench: Bench, tmp_path: Path
) -> None:
    bench.photo("a.png")
    elsewhere = tmp_path / "else, where"
    elsewhere.mkdir()
    os.rename(bench.photo("x.png"), elsewhere / "real.png")
    (bench.source / "link.png").symlink_to(elsewhere / "real.png")
    (tmp_path / "models").mkdir()
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin/docker").write_text(FAKE_DOCKER)
    (tmp_path / "bin/docker").chmod(0o755)
    docker = {"OPENUPSCALE_RUNNER": "docker", "DOCKER_LOG": str(tmp_path / "docker.json"),
              "PATH": f"{tmp_path}/bin:{bench.env['PATH']}"}  # fmt: skip
    result = bench.folder(**docker)
    assert result.returncode == 0, result.stderr
    assert bench.made() == ["a.2x.x4plus.png", "link.2x.x4plus.png"]
    log = json.loads((tmp_path / "docker.json").read_text())
    writable = {
        inside: outside for inside, (outside, readonly) in log["mounts"].items() if not readonly
    }
    assert writable == {"/output": str(bench.out)}
    assert log["mounts"]["/source/1"] == [str(elsewhere), True]
    assert log["args"][log["args"].index("--network") + 1] == "none"
    # A dry run may not even write to the output folder.
    assert "2 there already" not in bench.folder("--dry-run", **docker).stdout
    mounts = json.loads((tmp_path / "docker.json").read_text())["mounts"]
    assert mounts["/output"][1]


class Lines:
    """The program as the web app's worker uses it."""

    def __init__(self, bench: Bench, *options: str) -> None:
        self.bench, self.work = bench, bench.out / ".work"
        self.work.mkdir(parents=True)
        self.program = subprocess.Popen(
            [sys.executable, PROGRAM, "--work", self.work, *options], env=bench.env, text=True,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        )  # fmt: skip

    def ask(self, name: str, source: Path, **more: object) -> None:
        row = {"id": name, "source": str(source), "target": f"{self.bench.out}/{name}.jpg",
               "engine": "x4plus", "scale": 2, "clean": None, "format": "same", "quality": 95,
               "location": True, "area": None, **more}  # fmt: skip
        self.write(json.dumps(row))

    def write(self, line: str) -> None:
        assert self.program.stdin
        self.program.stdin.write(line + "\n")
        self.program.stdin.flush()

    def answer(self) -> dict:
        """The next one that is not only a start."""
        assert self.program.stdout
        while (row := json.loads(self.program.stdout.readline()))["state"] == "started":
            pass
        return row

    def end(self) -> int:
        assert self.program.stdin
        self.program.stdin.close()
        return self.program.wait(30)


def test_jobs_come_one_by_one_while_the_model_stays(bench: Bench) -> None:
    lines = Lines(bench)
    for name in ("one", "two"):
        lines.ask(name, bench.photo(f"{name}.png"))
        # Before the next is given: nothing waits for the end of the input.
        row = lines.answer()
        assert {key: row[key] for key in ("id", "state", "note", "pixels", "target")} == {
            "id": name, "state": "done", "note": "", "pixels": 1600, "target": f"{bench.out}/{name}.png",
        }  # fmt: skip
        assert row["seconds"] > 0
    lines.ask("three", bench.photo("three.png"), engine="webphoto")
    assert lines.answer()["state"] == "done"
    assert lines.end() == 0
    assert [line.split()[1] for line in bench.said("load")] == ["x4plus", "webphoto"]
    assert len(bench.said("start")) == 1


def test_a_line_that_is_no_job_is_answered(bench: Bench) -> None:
    lines = Lines(bench)
    photo = bench.photo("a.png")
    lines.write("{")
    assert lines.answer()["id"] is None
    for wrong in ({"scale": 3}, {"clean": "all"}, {"more": 1}, {"target": "a.jpg"}, {"quality": 0}):
        lines.ask("wrong", photo, **wrong)
        row = lines.answer()
        assert (row["id"], row["state"]) == ("wrong", "failed")
    lines.ask("right", photo)
    assert lines.answer()["state"] == "done"
    assert lines.end() == 0


def test_an_area_is_cut_out_and_has_no_metadata(bench: Bench) -> None:
    lines = Lines(bench)
    source = bench.photo("a.png", size=100)
    lines.ask("part", source, area={"x": 10, "y": 60, "w": 30, "h": 20})
    assert lines.answer()["pixels"] == 600
    with Image.open(bench.out / "part.png") as made, Image.open(source) as whole:
        assert made.size == (60, 40)
        found, expected = (np.asarray(picture.convert("RGB")).astype(int).mean((0, 1))
                           for picture in (made, whole.crop((10, 60, 40, 80))))  # fmt: skip
        assert np.abs(found - expected).max() < 1
    assert metadata.enhancement_of(bench.out / "part.png") is None
    lines.ask("outside", source, area={"x": 90, "y": 0, "w": 20, "h": 20})
    assert "not within its 100 x 100" in lines.answer()["note"]
    assert lines.end() == 0


def test_a_photo_that_hangs_is_given_up_and_the_others_go_on(bench: Bench) -> None:
    lines = Lines(bench, "--silence", "3")
    # As if it had been ended while it wrote.
    (lines.work / ".ou-left.png").write_text("half")
    lines.ask("hangs", bench.photo("hangs.png", HANGS))
    for name in ("b", "c"):
        lines.ask(name, bench.photo(f"{name}.png"))
    rows = {row["id"]: row for row in (lines.answer() for _ in range(3))}
    assert "no sign of life for 3 s" in rows["hangs"]["note"]
    assert rows["b"]["state"] == rows["c"]["state"] == "done"
    assert lines.end() == 0
    assert list(lines.work.iterdir()) == []


def test_a_card_that_never_answers_ends_the_run(bench: Bench) -> None:
    bench.env["STAND_IN_BROKEN"] = "hangs"
    lines = Lines(bench, "--silence", "3")
    lines.ask("a", bench.photo("a.png"))
    assert "does not start" in lines.answer()["note"]
    assert lines.program.wait(10) == 1


def test_a_finished_file_is_never_replaced(bench: Bench) -> None:
    lines = Lines(bench)
    (bench.out / "a.png").write_text("mine")
    lines.ask("a", bench.photo("x.png"))
    assert "is there already" in lines.answer()["note"]
    assert (bench.out / "a.png").read_text() == "mine"
    assert lines.end() == 0


def test_the_end_of_the_worker_ends_the_program_and_its_child(bench: Bench) -> None:
    lines = Lines(bench)
    lines.ask("a", bench.photo("a.png", HANGS))
    wait_for(lambda: bench.said("run"))
    children = (
        Path(f"/proc/{lines.program.pid}/task/{lines.program.pid}/children").read_text().split()
    )
    assert children
    lines.program.terminate()
    assert lines.program.wait(10) == 143
    assert not [pid for pid in children if Path(f"/proc/{pid}").exists()]


def test_a_job_says_the_same_after_a_round_trip() -> None:
    job = photo_jobs.Job("1", Path("/a\udcff.jpg"), Path("/b.jpg"), "x4plus", clean="jpeg",
                         area=photo_jobs.Area(1, 2, 3, 4))  # fmt: skip
    assert photo_jobs.parse(job.line()) == job
    assert job.chain == ("dejpg", "x4plus")


def test_a_large_photo_waits_for_room_and_is_not_passed_by_small_ones(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    models = types.SimpleNamespace(photo_model=None, hold_to=None)
    monkeypatch.setitem(sys.modules, "photo_models", models)
    monkeypatch.setitem(sys.modules, "tiles", types.SimpleNamespace(NoRoom=OSError, enlarge=None))
    monkeypatch.delitem(sys.modules, "photo_run", raising=False)
    import photo_run

    room, order = photo_run.Room(400), []

    def take(amount: float) -> None:
        room.take(amount)
        order.append(amount)

    room.take(300)
    # One that is larger than all the room gets it alone.
    large, small = (threading.Thread(target=take, args=(size,), daemon=True) for size in (900, 50))
    large.start()
    time.sleep(0.2)
    small.start()
    time.sleep(0.2)
    assert order == []
    room.give(300)
    large.join(5)
    assert order == [900]
    room.give(900)
    small.join(5)
    assert order == [900, 50]
    sys.modules.pop("photo_run")
