"""Which files are taken, where results go, and what is refused. Needs ffmpeg with CPU encoders only."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "openupscale.sh"

sys.path.insert(0, str(ROOT / "scripts"))
from inventory import VIDEO

PLAIN = ("--height", "480", "--model", "lanczos", "--motion", "progressive")


def ffmpeg(*args: object) -> None:
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *map(str, args)], check=True)


def clip(
    path: Path, *extra: object, size: str = "128x96", seconds: float = 0.4, codec: str = "mpeg4"
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg("-f", "lavfi", "-i", f"testsrc=size={size}:rate=25:duration={seconds}", *extra,
           "-c:v", codec, path)  # fmt: skip
    return path


def run(*args: object, cwd: Path = ROOT, **env: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(SCRIPT), *map(str, args)], capture_output=True, text=True, check=False, cwd=cwd,
        env={**os.environ, "OPENUPSCALE_ENCODER": "x265", **env},
    )  # fmt: skip


def probe(path: Path) -> dict:
    done = subprocess.run(
        ["ffprobe", "-v", "error", "-of", "json", "-show_streams", "-show_format",
         "-show_chapters", str(path)],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    return json.loads(done.stdout)


def stub(folder: Path, name: str, script: str) -> str:
    """A PATH where one tool is replaced."""
    folder.mkdir(exist_ok=True)
    (folder / name).write_text(f"#!/usr/bin/env bash\n{script}\n")
    (folder / name).chmod(0o755)
    return f"{folder}:{os.environ['PATH']}"


# Names and formats


def test_videos_that_differ_only_in_extension_both_get_a_result(tmp_path: Path) -> None:
    for name in ("a.avi", "a.mkv", "b.avi"):
        clip(tmp_path / "in" / name)
    result = run("upscale", tmp_path / "in", "-o", tmp_path / "out", *PLAIN)
    assert result.returncode == 0, result.stderr
    made = sorted(file.name for file in (tmp_path / "out").iterdir())
    assert made == ["a.avi.480p.mkv", "a.mkv.480p.mkv", "b.480p.mkv"]


def test_another_video_with_the_same_name_is_not_taken_for_done(tmp_path: Path) -> None:
    first = clip(tmp_path / "S1" / "01.avi")
    second = clip(tmp_path / "S2" / "01.avi", seconds=0.8)
    assert run("upscale", first, "-o", tmp_path / "out", *PLAIN).returncode == 0
    result = run("upscale", second, "-o", tmp_path / "out", *PLAIN)
    assert result.returncode != 0
    assert "made from another video" in result.stderr


@pytest.mark.parametrize("container", ["mkv", "mp4"])
def test_a_finished_file_is_kept_and_other_settings_are_reported(
    tmp_path: Path, container: str
) -> None:
    source = clip(tmp_path / "in" / "a.avi")
    asked = ("upscale", source, "-o", tmp_path / "out", *PLAIN, "--container", container)
    assert run(*asked).returncode == 0
    (made,) = (tmp_path / "out").iterdir()
    before = made.stat()
    again, other = run(*asked), run(*asked, "--quality", "best")
    for result in (again, other):
        assert result.returncode == 0, result.stderr
        assert "skip (already done)" in result.stdout
    assert "other settings" not in again.stdout
    assert "other settings (OpenUpscale lanczos 480p hevc 8-bit balanced" in other.stdout
    assert (made.stat().st_ino, made.stat().st_mtime_ns) == (before.st_ino, before.st_mtime_ns)


def test_compared_versions_do_not_name_their_model(tmp_path: Path) -> None:
    source = clip(tmp_path / "in" / "a.avi", seconds=1)
    result = run("compare", source, "-o", tmp_path / "out", "--height", "480", "--seconds", "1",
                 "--models", "lanczos,lanczos")  # fmt: skip
    assert result.returncode == 0, result.stderr
    versions = list((tmp_path / "out").rglob("*.mkv"))
    assert len(versions) == 2
    assert not any("lanczos" in json.dumps(probe(file)) for file in versions)


def test_every_known_format_is_taken_and_the_rest_is_counted(tmp_path: Path) -> None:
    folder = tmp_path / "in"
    original = clip(folder / "a0.avi")
    # A disc image holds videos; it is not one.
    formats = sorted(VIDEO - {".iso", ".avi"})
    for number, extension in enumerate(formats, 1):
        (folder / f"a{number}{extension.upper()}").write_bytes(original.read_bytes())
    for other in ("a.srt", "cover.jpg", "._z.mp4", ".hidden/b.avi"):
        (folder / other).parent.mkdir(exist_ok=True)
        (folder / other).write_bytes(original.read_bytes())
    result = run("upscale", folder, "-o", tmp_path / "out", "--dry-run")
    assert result.returncode == 0, result.stderr
    assert result.stdout.count("plan: ") == len(formats) + 1
    assert "2 files that are not videos" in result.stdout
    assert f"{folder}/." not in result.stdout


def test_the_web_app_takes_the_same_formats() -> None:
    lists = [
        set(re.search(r"\\\.\(([a-z0-9|]+)\)\$", (ROOT / file).read_text())[1].split("|"))
        for file in ("openupscale.sh", "backend/app/services/media.py")
    ]
    assert lists[0] == lists[1] == {name[1:] for name in VIDEO - {".iso"}}


@pytest.mark.parametrize(
    ("name", "options"),
    [
        ("a.vob", ("-target", "ntsc-dvd")),
        ("a.dv", ("-target", "ntsc-dv")),
        ("a.m2ts", ("-c:v", "libx264")),
        ("a.webm", ("-c:v", "libvpx")),
        ("a.flv", ("-c:v", "flv1")),
        ("a.m2v", ("-c:v", "mpeg2video")),
        ("a.3gp", ("-c:v", "libx264")),
    ],
)
def test_camcorder_disc_and_phone_formats_go_all_the_way(
    tmp_path: Path, name: str, options: tuple[str, ...]
) -> None:
    source = tmp_path / "in" / name
    source.parent.mkdir()
    ffmpeg("-f", "lavfi", "-i", "testsrc=size=176x144:rate=30000/1001:duration=1", *options, source)
    result = run("upscale", source, "-o", tmp_path / "out", "--height", "720", *PLAIN[2:])
    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / "out" / "a.720p.mkv").is_file()


def test_a_clip_trimmed_without_encoding_is_whole(tmp_path: Path) -> None:
    """Phones and `ffmpeg -c copy` keep the pictures from the key picture before the cut, and hide them."""
    whole = clip(tmp_path / "whole.mp4", "-g", 100, seconds=4)
    source = tmp_path / "in" / "a.mp4"
    source.parent.mkdir()
    ffmpeg("-ss", 2, "-i", whole, "-c", "copy", source)
    result = run("upscale", source, "-o", tmp_path / "out", *PLAIN)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "pictures are missing" not in result.stdout
    assert probe(tmp_path / "out" / "a.480p.mkv")["format"]["duration"].startswith("2.0")


def test_joined_disc_recordings_keep_all_their_time(tmp_path: Path) -> None:
    part = tmp_path / "part.vob"
    ffmpeg("-f", "lavfi", "-i", "testsrc=size=176x144:rate=30000/1001:duration=2", "-f", "lavfi", "-i",
           "sine=duration=2", "-target", "ntsc-dvd", part)  # fmt: skip
    source = tmp_path / "in" / "two.vob"
    source.parent.mkdir()
    source.write_bytes(part.read_bytes() * 2)
    result = run("upscale", source, "-o", tmp_path / "out", "--height", "720", *PLAIN[2:])
    assert result.returncode == 0, result.stdout + result.stderr
    made = probe(tmp_path / "out" / "two.720p.mkv")
    assert float(made["format"]["duration"]) == pytest.approx(4, abs=0.2)


def test_awkward_names_and_links(tmp_path: Path) -> None:
    original = clip(tmp_path / "store" / "x.avi")
    show = tmp_path / 'Show: X, "Y"' / "a.b"
    show.mkdir(parents=True)
    (show / "S01:Pilot.avi").write_bytes(original.read_bytes())
    (show / "noext").write_bytes(original.read_bytes())
    (tmp_path / "linked").symlink_to(show)
    # A relative output folder too.
    for source, folder, out in (
        ("S01:Pilot.avi", show, "../out"),
        ("a.b/noext", show.parent, "../out"),
        ("linked", tmp_path, "linked out"),
    ):
        result = run("upscale", source, "-o", out, *PLAIN, cwd=folder)
        assert result.returncode == 0, result.stdout + result.stderr
    made = sorted(str(file.relative_to(tmp_path)) for file in tmp_path.rglob("*.mkv"))
    assert made == [
        'Show: X, "Y"/out/S01:Pilot.480p.mkv',
        "linked out/S01:Pilot.480p.mkv",
        "out/noext.480p.mkv",
    ]


def test_docker_gets_whole_absolute_folders_and_the_chosen_card(tmp_path: Path) -> None:
    source = clip(tmp_path / "in" / "a.avi")
    log = tmp_path / "docker.log"
    path = stub(tmp_path / "bin", "docker",
                f'[[ $1 == image ]] || {{ printf "%s\\n" "$@" > "{log}"; exit 1; }}')  # fmt: skip
    folder = tmp_path / 'Star: "X", 1'
    folder.mkdir()
    run("upscale", source, "-o", "out", *PLAIN, "--gpu", "2", cwd=folder, PATH=path,
        OPENUPSCALE_RUNNER="docker", MODEL_STORE_DIR=str(tmp_path / "none"))  # fmt: skip
    args = log.read_text().splitlines()
    mounts = [args[i + 1] for i, arg in enumerate(args) if arg == "--mount"]
    quoted = str(folder).replace('"', '""')
    assert re.fullmatch(
        rf'type=bind,"src={re.escape(quoted)}/out/\.work\.\w+",dst=/work', mounts[0]
    )
    assert args[args.index("--gpus") + 1] == "device=2"


def test_the_card_is_the_one_nvidia_smi_numbers(tmp_path: Path) -> None:
    source = clip(tmp_path / "in" / "a.avi")
    log = tmp_path / "card"
    path = stub(tmp_path / "bin", "python3",
                f'echo "$CUDA_DEVICE_ORDER $CUDA_VISIBLE_DEVICES" > "{log}"; exit 1')  # fmt: skip
    run("upscale", source, "-o", tmp_path / "out", *PLAIN, "--gpu", "2", PATH=path)
    assert log.read_text().split() == ["PCI_BUS_ID", "2"]


# Where results may go


def test_a_media_folder_is_never_written_to(tmp_path: Path) -> None:
    source = clip(tmp_path / "tv" / "Show" / "S1" / "a.avi")
    for target in (source, source.parent):
        result = run("upscale", target, "-o", tmp_path / "tv" / "Show", *PLAIN,
                     MEDIA_TV=str(tmp_path / "tv"))  # fmt: skip
        assert result.returncode != 0
        assert "inside a media folder (MEDIA_TV" in result.stderr
    assert [file.name for file in (tmp_path / "tv").rglob("*")] == ["Show", "S1", "a.avi"]


def test_one_file_may_have_the_output_folder_beside_it(tmp_path: Path) -> None:
    source = clip(tmp_path / "a.avi")
    assert run("upscale", source, "-o", tmp_path / "output", *PLAIN).returncode == 0
    refused = run("upscale", source, "-o", tmp_path, *PLAIN)
    assert refused.returncode != 0
    assert "must not be the folder of the source" in refused.stderr


def test_the_engine_folder_may_not_be_in_a_media_folder(tmp_path: Path) -> None:
    source = clip(tmp_path / "tv" / "a.avi")
    result = run("upscale", source, "-o", tmp_path / "out", *PLAIN, MEDIA_TV=str(tmp_path / "tv"),
                 ENGINE_CACHE_DIR=str(tmp_path / "tv" / "engines"))  # fmt: skip
    assert result.returncode != 0
    assert "ENGINE_CACHE_DIR must not be inside a media folder (MEDIA_TV" in result.stderr
    assert [file.name for file in (tmp_path / "tv").iterdir()] == ["a.avi"]


def test_a_file_that_appeared_during_the_run_is_kept(tmp_path: Path) -> None:
    source = clip(tmp_path / "in" / "a.avi")
    target = tmp_path / "out" / "a.480p.mkv"
    path = stub(tmp_path / "bin", "python3",
                f'echo precious > "{target}"; exec {sys.executable} "$@"')  # fmt: skip
    result = run("upscale", source, "-o", target.parent, *PLAIN, PATH=path)
    assert target.read_text() == "precious\n"
    assert result.returncode != 0
    assert "appeared during the run" in result.stderr


# What counts as whole


def checked(source: str, result: str) -> subprocess.CompletedProcess[str]:
    """check_result on two files with these numbers of pictures and seconds."""
    script = f"""source "{ROOT}/scripts/place.sh"
        die() {{ echo "$*" >&2; exit 1; }}
        count_streams() {{ echo 1; }}
        shown_pictures() {{ echo; }}
        picture_span() {{ [[ $1 == source ]] && echo "{source}" || echo "{result}"; }}
        check_result source result 1"""
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=False)


@pytest.mark.parametrize(
    ("result", "said"),
    [
        ("14725 589", "lasts 589 s instead of 600 s"),
        ("14600 600", "has 14600 of 15000 frames"),
    ],
)
def test_a_result_that_lacks_time_or_pictures_is_refused(result: str, said: str) -> None:
    done = checked("15000 600", result)
    assert done.returncode != 0
    assert said in done.stderr


def test_a_few_missing_pictures_are_said(tmp_path: Path) -> None:
    done = checked("15000 600", "14990 599.6")
    assert (done.returncode, done.stderr) == (0, "")
    assert done.stdout == "note: 10 of 15000 pictures are missing\n"
    assert checked("15000 600", "15000 600").stdout == ""


# What is not started


@pytest.mark.parametrize("size", ["1920x1080", "3840x2160", "1920x800", "1080x1920"])
def test_video_that_is_big_enough_is_left_alone(tmp_path: Path, size: str) -> None:
    source = clip(tmp_path / "in" / "a.avi", size=size, seconds=0.1)
    small = clip(tmp_path / "in" / "b.avi")
    asked = ("-o", tmp_path / "out", "--dry-run")
    result = run("upscale", source.parent, *asked)
    assert result.returncode == 0, result.stderr
    assert re.search(r"^skip \(a\.avi has \d+ lines already", result.stdout, re.MULTILINE)
    assert re.findall(r"plan: (\S+)", result.stdout) == [str(small)]
    assert "plan: " in run("upscale", source, *asked, "--force").stdout
    assert "add --force" in run("preview", source, *asked).stderr


def test_two_runs_on_one_folder_share_the_work(tmp_path: Path) -> None:
    source = clip(tmp_path / "in" / "a.avi")
    log = tmp_path / "engine.log"
    path = stub(tmp_path / "bin", "python3",
                f'echo run >> "{log}"; sleep 3; exec {sys.executable} "$@"')  # fmt: skip
    command = [str(a) for a in (SCRIPT, "upscale", source, "-o", tmp_path / "out", *PLAIN)]
    env = {**os.environ, "OPENUPSCALE_ENCODER": "x265", "PATH": path}
    with subprocess.Popen(command, env=env, stdout=subprocess.PIPE, text=True) as first:
        deadline = time.monotonic() + 30
        while not log.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        second = subprocess.run(command, env=env, capture_output=True, text=True, check=False)
        said, _ = first.communicate(timeout=60)
    assert "done: " in said
    assert second.returncode == 0, second.stderr
    assert "skip (another run is making it)" in second.stdout
    assert log.read_text().split() == ["run"]
    assert [file.name for file in (tmp_path / "out").iterdir()] == ["a.480p.mkv"]


def test_what_a_killed_run_left_is_taken_over(tmp_path: Path) -> None:
    source = clip(tmp_path / "in" / "a.avi")
    asked = ("upscale", source, "-o", tmp_path / "out", *PLAIN)
    path = stub(tmp_path / "bin", "python3", "kill -9 $PPID")
    assert run(*asked, PATH=path).returncode != 0
    (left,) = (tmp_path / "out").iterdir()
    assert left.name.startswith(".work.")
    assert run(*asked).returncode == 0
    assert [file.name for file in (tmp_path / "out").iterdir()] == ["a.480p.mkv"]


def test_a_full_disk_is_noticed_before_the_work(tmp_path: Path) -> None:
    source = clip(tmp_path / "in" / "a.avi", size="640x360", seconds=2)
    path = stub(tmp_path / "bin", "df", "printf 'head\\ndisk 9 9 5000 1%% /\\n'")
    asked = (source, "-o", tmp_path / "out", *PLAIN[:4])
    # A sample is cut out without loss first.
    result = run("preview", *asked, "--motion", "progressive", PATH=path)
    assert result.returncode != 0
    assert "not enough disk space" in result.stderr
    assert "upscaling" not in result.stdout
    # Without that step 5 MB are plenty, also to repair motion.
    for motion in ("progressive", "bob"):
        out = tmp_path / motion
        done = run("upscale", source, "-o", out, *PLAIN[:4], "--motion", motion, PATH=path)
        assert done.returncode == 0, done.stderr


# Shape, sound and the rest of the file


def test_the_shape_can_be_corrected(tmp_path: Path) -> None:
    source = clip(tmp_path / "in" / "a.avi", size="720x480")
    asked = ("upscale", source, "-o", tmp_path / "out", "--dry-run")
    wrong = run(*asked)
    assert "(1620x1080" in wrong.stdout
    assert "neither 4:3 nor 16:9" in wrong.stdout
    right = run(*asked, "--aspect", "4:3")
    assert "(1440x1080" in right.stdout
    assert "neither" not in right.stdout
    assert "(1920x1080" in run(*asked, "--aspect", "16:9").stdout
    assert "--aspect must be" in run(*asked, "--aspect", "5:4").stderr


@pytest.mark.parametrize("motion", ["progressive", "bob"])
def test_fonts_chapters_and_title_are_kept(tmp_path: Path, motion: str) -> None:
    (tmp_path / "f.ttf").write_bytes(b"a font")
    (tmp_path / "a.srt").write_text("1\n00:00:00,000 --> 00:00:00,300\nHello\n")
    (tmp_path / "meta").write_text(
        ";FFMETADATA1\ntitle=Pilot\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=200\ntitle=One\n"
    )
    source = clip(tmp_path / "in" / "a.mkv", "-i", tmp_path / "a.srt", "-i", tmp_path / "meta",
                  "-map_metadata", 2, "-attach", tmp_path / "f.ttf", "-metadata:s:t",
                  "mimetype=application/x-truetype-font", "-c:s", "ass")  # fmt: skip
    asked = ("upscale", source, "-o", tmp_path / "out", *PLAIN[:4], "--motion", motion)
    result = run(*asked)
    assert result.returncode == 0, result.stderr
    made = probe(tmp_path / "out" / "a.480p.mkv")
    kinds = [stream["codec_type"] for stream in made["streams"]]
    assert kinds == ["video", "subtitle", "attachment"]
    assert made["format"]["tags"]["title"] == "Pilot"
    assert [chapter["tags"]["title"] for chapter in made["chapters"]] == ["One"]
    # MP4 has no place for a font.
    assert run(*asked, "--container", "mp4").returncode == 0


@pytest.mark.parametrize(
    ("damage", "message"),
    [
        ("-c copy -an", "0 of 1 audio tracks"),
        ("-c copy -bsf:v setts=pts=PTS*2:dts=DTS*2", "output lasts"),
        ("-c copy -frames:v 5", "of 25 frames"),
    ],
)
def test_a_result_that_lost_something_is_not_published(
    tmp_path: Path, damage: str, message: str
) -> None:
    source = clip(tmp_path / "in" / "a.mkv", "-f", "lavfi", "-i", "sine=duration=3", "-c:a", "aac",
                  seconds=3)  # fmt: skip
    if "frames" in message:
        source = clip(tmp_path / "in" / "a.mkv", seconds=1)
    real = subprocess.run(
        ["which", "ffmpeg"], capture_output=True, text=True, check=True
    ).stdout.strip()
    # Damages the finished file just after it was written.
    path = stub(tmp_path / "bin", "ffmpeg", f"""
        {real} "$@" || exit
        for file; do :; done
        [[ $file != *final.mkv ]] || {{ {real} -v error -y -i "$file" {damage} "$file.mkv" && mv "$file.mkv" "$file"; }}
        """)  # fmt: skip
    result = run("upscale", source, "-o", tmp_path / "out", *PLAIN, PATH=path)
    assert result.returncode != 0
    assert message in result.stderr
    assert list((tmp_path / "out").iterdir()) == []


# Preview


def test_preview_of_a_short_video(tmp_path: Path) -> None:
    source = clip(tmp_path / "in" / "a.avi", seconds=4)
    asked = ("preview", source, "-o", tmp_path / "out", *PLAIN)
    result = run(*asked)
    assert result.returncode == 0, result.stderr
    picture = Path(result.stdout.splitlines()[-1].removeprefix("compare: "))
    assert probe(picture)["streams"][0]["width"] == 2 * 640
    # A dry run keeps the earlier sample.
    made = tmp_path / "out" / "previews" / "a.480p.mkv"
    assert run(*asked, "--dry-run").returncode == 0
    assert made.is_file()
    late = run(*asked, "--start", "9")
    assert late.returncode != 0
    assert "past the end" in late.stderr
    assert made.is_file()


def test_preview_begins_where_asked(tmp_path: Path) -> None:
    # Black, and white from second 8 on. 08 is a number like any other.
    source = tmp_path / "in" / "a.avi"
    source.parent.mkdir()
    ffmpeg("-f", "lavfi", "-i", "color=black:s=128x96:r=25:d=8,format=yuv420p", "-f", "lavfi", "-i",
           "color=white:s=128x96:r=25:d=4,format=yuv420p", "-filter_complex", "concat", "-c:v",
           "mpeg4", source)  # fmt: skip
    result = run("preview", source, "-o", tmp_path / "out", *PLAIN, "--start", "08")
    assert result.returncode == 0, result.stderr
    pixel = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", tmp_path / "out/previews/a.480p.mkv", "-vf", "scale=1:1",
         "-frames:v", "1", "-pix_fmt", "gray", "-f", "rawvideo", "-"],
        capture_output=True, check=True,
    ).stdout[0]  # fmt: skip
    assert pixel > 200
