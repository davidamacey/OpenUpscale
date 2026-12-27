"""Motion handling on generated clips with a known answer. Needs ffmpeg; no GPU or Docker."""

import csv
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def ffmpeg(*args: object) -> str:
    command = ["ffmpeg", "-nostdin", "-v", "error", *map(str, args)]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout


def clip(path: Path, rate: str, vf: str, frames: int) -> Path:
    # testsrc, not testsrc2: ffmpeg's idet misreads testsrc2 as interlaced even when progressive.
    path.parent.mkdir(exist_ok=True)
    source = f"testsrc=size=360x240:rate={rate}"
    ffmpeg("-f", "lavfi", "-i", source, "-vf", vf, "-frames:v", frames, "-c:v", "ffv1", path)
    return path


def motion(function: str, *args: object) -> str:
    script = f'source "{ROOT}/scripts/motion.sh"; {function} "$@"'
    command = ["bash", "-c", script, "bash", *map(str, args)]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()


def frame_hashes(path: Path, vf: str = "null") -> list[str]:
    out = ffmpeg(
        "-i", path, "-vf", vf, "-fps_mode", "passthrough",
        "-pix_fmt", "yuv420p", "-f", "framemd5", "-",
    )  # fmt: skip
    return [line.split(",")[-1].strip() for line in out.splitlines() if not line.startswith("#")]


TELECINE = "telecine=first_field=top:pattern=23"
INTERLEAVE = "tinterlace=mode=interleave_top"


@pytest.mark.parametrize(
    ("rate", "vf", "expected"),
    [
        ("30000/1001", "null", "progressive"),
        ("24000/1001", TELECINE, "ivtc"),
        ("60000/1001", INTERLEAVE, "bob"),
    ],
)
def test_detects_how_frames_were_stored(tmp_path: Path, rate: str, vf: str, expected: str) -> None:
    source = clip(tmp_path / "a.mkv", rate, vf, 150)
    assert motion("detect_motion", source).split()[0] == expected


# A rich texture that pans every frame; the library's lossy codecs add their own noise to it.
# Seeded noise, so every run gets the same pictures.
TEXTURE = (
    "color=c=gray:s=400x150:r={rate},format=yuv420p,noise=c0_seed=7:c0s=100:c0f=u,"
    "trim=end_frame=1,scale=1600:600:flags=bicubic,loop=loop=-1:size=1,setpts=N/({rate})/TB,"
    "crop=720:480:x='mod(n*{speed},800)':y='mod(n*{speed}*2/3,100)'"
)
CODINGS = {
    "xvid_1100k": ["-c:v", "mpeg4", "-b:v", "1100k"],
    "xvid_q3": ["-c:v", "mpeg4", "-q:v", "3"],
    "dvd_6m": ["-c:v", "mpeg2video", "-b:v", "6M", "-flags", "+ilme+ildct"],
    "h264_crf20": ["-c:v", "libx264", "-preset", "fast", "-crf", "20"],
}
# how the frames were stored: source rate, filter, expected mode and parity
STORED = {
    "telecine_tff": ("24000/1001", "telecine=first_field=top:pattern=23", "ivtc tff"),
    "telecine_bff": ("24000/1001", "telecine=first_field=bottom:pattern=23", "ivtc bff"),
    "animation_on_twos": (
        "12000/1001",
        "fps=24000/1001,telecine=first_field=top:pattern=23",
        "ivtc tff",
    ),
    "interlaced_tff": ("60000/1001", "tinterlace=mode=interleave_top", "bob tff"),
    "interlaced_bff": ("60000/1001", "tinterlace=mode=interleave_bottom", "bob bff"),
    "progressive": ("30000/1001", "null", "progressive"),
}


def lossy_clip(path: Path, stored: str, coding: str, speed: int, grain: bool = False) -> Path:
    rate, vf, _ = STORED[stored]
    noise = ",noise=alls=8:allf=t:all_seed=11" if grain else ""
    if stored.startswith("interlaced"):
        speed //= 2  # the same pan on screen: a field lasts half as long as a frame
    source = TEXTURE.format(rate=rate, speed=speed) + noise
    ffmpeg("-f", "lavfi", "-i", f"{source},{vf}", "-frames:v", 150, *CODINGS[coding], path)
    return path


PANS = [(2, False), (6, True)]
FULL_GRID = [(s, c, *pan) for s in STORED for c in CODINGS for pan in PANS]
# Every way of storing with each pan, and every coding with each pan.
SAMPLE = [
    (stored, list(CODINGS)[(i + turn) % len(CODINGS)], *PANS[turn])
    for turn in (0, 1)
    for i, stored in enumerate(STORED)
]


def assert_storage_is_found(
    folder: Path, stored: str, coding: str, speed: int, grain: bool
) -> None:
    found = motion("detect_motion", lossy_clip(folder / "a.mkv", stored, coding, speed, grain))
    assert found.startswith(STORED[stored][2]), found


@pytest.mark.parametrize(("stored", "coding", "speed", "grain"), SAMPLE)
def test_detects_lossy_clips(
    tmp_path: Path, stored: str, coding: str, speed: int, grain: bool
) -> None:
    assert_storage_is_found(tmp_path, stored, coding, speed, grain)


# Not in a plain run: see the motion-grid tier in scripts/guards/tiers.toml.
@pytest.mark.motion_grid
@pytest.mark.parametrize(("stored", "coding", "speed", "grain"), FULL_GRID)
def test_detects_every_lossy_clip(
    tmp_path: Path, stored: str, coding: str, speed: int, grain: bool
) -> None:
    assert_storage_is_found(tmp_path, stored, coding, speed, grain)


# On this pan idet cannot decide any frame after matching with the right field order.
def test_interlaced_video_idet_cannot_judge_is_not_mistaken_for_film(tmp_path: Path) -> None:
    source = lossy_clip(tmp_path / "a.mkv", "interlaced_tff", "xvid_q3", 8)
    assert motion("detect_motion", source) == "bob tff"


# A drawn film on a DVD: true interlaced video in which most pictures move as film does.
@pytest.mark.parametrize(("said", "expected"), [("tff", "bob tff"), ("prog", "progressive tff")])
def test_partly_interlaced_video_is_interlaced_where_the_file_says_so(
    tmp_path: Path, said: str, expected: str
) -> None:
    source = tmp_path / "a.mkv"
    # Nine tenths of it move once a picture, as film does, and the last part once a field.
    moving = TEXTURE.format(rate=50, speed=1).replace("n*1", "if(lt(n,540),floor(n/2)*2,n)")
    ffmpeg(
        "-f", "lavfi", "-i", f"{moving},{INTERLEAVE},setfield={said}", "-frames:v", 300,
        *CODINGS["dvd_6m"][:4], *(["-flags", "+ilme+ildct"] if said == "tff" else []), source,
    )  # fmt: skip
    assert motion("detect_motion", source) == expected


def test_an_ffmpeg_that_crashes_while_matching_is_no_sign_of_clean_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = clip(tmp_path / "a.mkv", "50", INTERLEAVE, 100)
    real = shutil.which("ffmpeg")
    fake = tmp_path / "bin/ffmpeg"
    fake.parent.mkdir()
    fake.write_text(f'#!/bin/sh\ncase "$*" in *fieldmatch*) exit 139 ;; esac\nexec {real} "$@"\n')
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", str(fake.parent), prepend=":")
    assert motion("detect_motion", source) == "bob tff"


@pytest.mark.parametrize("rate", ["25", "30000/1001"])
def test_shifted_fields_are_matched_without_dropping_frames(tmp_path: Path, rate: str) -> None:
    # Progressive pictures whose bottom field arrives one frame late: every frame is unique.
    # Not covered: at 1100 kb/s compression can leave the matched frames combed, which reads "bob".
    shifted = "setfield=tff,separatefields,select='gt(n,0)',weave=first_field=bottom"
    source = tmp_path / "a.mkv"
    texture = TEXTURE.format(rate=rate, speed=6)
    ffmpeg(
        "-f", "lavfi", "-i", f"{texture},{shifted}", "-frames:v", 150,
        *CODINGS["xvid_q3"], source,
    )  # fmt: skip
    assert motion("detect_motion", source).split()[0] == "match"


def test_inverse_telecine_returns_the_original_pictures(tmp_path: Path) -> None:
    # testsrc2 changes on every frame, so each recovered picture can be told apart exactly.
    source = "testsrc2=size=720x480:rate=24000/1001"
    original, telecined = tmp_path / "film.mkv", tmp_path / "tv.mkv"
    ffmpeg("-f", "lavfi", "-i", source, "-frames:v", 120, "-c:v", "ffv1", original)
    ffmpeg(
        "-f", "lavfi", "-i", source, "-vf", TELECINE, "-frames:v", 150, "-c:v", "ffv1", telecined
    )
    restored = frame_hashes(telecined, motion("motion_filter", "ivtc", "tff"))
    assert restored == frame_hashes(original)


@pytest.mark.parametrize("coding", ["dvd_6m", "xvid_q3"])
def test_inverse_telecine_after_lossy_coding_gives_every_picture_in_its_place(
    tmp_path: Path, coding: str
) -> None:
    source = TEXTURE.format(rate="24000/1001", speed=6)
    original = tmp_path / "film.mkv"
    ffmpeg("-f", "lavfi", "-i", source, "-frames:v", 120, "-c:v", "ffv1", original)
    coded = lossy_clip(tmp_path / "tv.mkv", "telecine_tff", coding, 6)
    in_order = "settb=1/24000,setpts=N*1001"
    graph = (
        f"[0:v]{motion('motion_filter', 'ivtc', 'tff')},{in_order}[a];[1:v]{in_order}[b];"
        "[a][b]psnr=stats_file=-"
    )
    report = ffmpeg("-i", coded, "-i", original, "-filter_complex", graph, "-f", "null", "-")
    loss = [float(line.split("psnr_y:")[1].split()[0]) for line in report.splitlines()]
    # A picture made of the fields of two neighbours, or one in another's place, comes to about 20 dB.
    assert len(loss) == 120
    assert min(loss) > 30, sorted(loss)[:8]


def test_interlaced_video_keeps_every_field_as_a_frame(tmp_path: Path) -> None:
    source = clip(tmp_path / "i.mkv", "60000/1001", INTERLEAVE, 60)
    frames = len(frame_hashes(source))
    assert len(frame_hashes(source, motion("motion_filter", "bob", "tff"))) == 2 * frames


@pytest.mark.parametrize(("vf", "rate", "frames"), [(TELECINE, "24000/1001", 120),
                                                   ("null", "30000/1001", 150)])  # fmt: skip
def test_whole_run_with_the_plain_resize_engine(
    tmp_path: Path, vf: str, rate: str, frames: int
) -> None:
    source = clip(tmp_path / "in" / "in.mkv", rate, vf, 150)
    out = tmp_path / "out"
    result = subprocess.run(
        [ROOT / "openupscale.sh", "upscale", source, "-o", out, "--height", "720",
         "--model", "lanczos"],
        env={**os.environ, "OPENUPSCALE_ENCODER": "x265"},
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert result.returncode == 0, result.stderr
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
         "stream=width,height,nb_read_frames", "-of", "csv=p=0", out / "in.720p.mkv"],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    assert probe.stdout.strip() == f"1080,720,{frames}"


WHITE_ENGINE = r"""#!/usr/bin/env bash
# Stands in for docker: every engine but the plain resize turns the picture white, so its file can be told apart.
[[ $1 == image ]] && exit 0
while (($#)); do
    case $1 in
        --mount)
            [[ $2 != *,dst=/work ]] || { work=${2#*\"src=} && work=${work%\",dst=/work}; }
            [[ $2 != *,dst=/source/* ]] || { in=${2#*\"src=} && in=${in%\",dst=*}; }
            ;;
        --output) out=$work${2#/work} ;;
        --engine) engine=$2 ;;
        --height) height=$2 ;;
    esac
    shift
done
[[ $engine == lanczos ]] && invert= || invert=,negate
ffmpeg -nostdin -v error -y -i "$in" -vf "scale=-2:$height$invert" "$out"
"""


def brightness(path: Path) -> int:
    command = ["ffmpeg", "-v", "error", "-i", path, "-frames:v", "1"]
    command += ["-vf", "scale=1:1", "-pix_fmt", "gray", "-f", "rawvideo", "-"]
    return subprocess.run(command, check=True, capture_output=True).stdout[0]


@pytest.mark.parametrize("order", ["cat", "tac"])
def test_compare_is_blind_and_writes_a_key(tmp_path: Path, order: str) -> None:
    """`order` stands in for shuf: the engines as given, or the other way round."""
    source = tmp_path / "in" / "in.mkv"
    source.parent.mkdir()
    ffmpeg(
        "-f", "lavfi", "-i", "color=black:s=360x240:r=30", "-frames:v", 60, "-c:v", "ffv1", source
    )
    tools = tmp_path / "bin"
    tools.mkdir()
    for name, script in {"docker": WHITE_ENGINE, "shuf": f"#!/bin/sh\nexec {order}\n"}.items():
        (tools / name).write_text(script)
        (tools / name).chmod(0o755)
    engines = ["lanczos", "anime"]
    result = subprocess.run(
        [ROOT / "openupscale.sh", "compare", source, "-o", tmp_path / "out", "--height", "480",
         "--models", ",".join(engines), "--start", "0", "--seconds", "2"],
        env={**os.environ, "PATH": f"{tools}:{os.environ['PATH']}",
             "OPENUPSCALE_RUNNER": "docker"},
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert result.returncode == 0, result.stderr
    assert not any(name in result.stdout for name in engines)
    (run_dir,) = (tmp_path / "out" / "compare").iterdir()
    assert (run_dir / "sheet.png").stat().st_size > 0
    with (run_dir / "key.csv").open() as key:
        rows = {row["label"]: row["model"] for row in csv.DictReader(key)}
    assert list(rows.values()) == (engines if order == "cat" else engines[::-1])
    white = {f.stem: brightness(f) > 128 for f in run_dir.glob("*.mkv")}
    assert white == {label: model != "lanczos" for label, model in rows.items()}


# idet flags testsrc2 as combed in both field orders about equally; real interlacing has one order.
def test_combing_in_both_field_orders_is_not_interlacing(tmp_path: Path) -> None:
    source = tmp_path / "a.mp4"
    pattern = "testsrc2=s=640x480:r=30000/1001"
    ffmpeg("-f", "lavfi", "-i", pattern, "-t", 12, "-c:v", "libx264", source)
    assert motion("detect_motion", source).split()[0] == "progressive"


def detect(source: Path) -> tuple[str, str]:
    """The answer, and what was said about it."""
    script = f'source "{ROOT}/scripts/motion.sh"; detect_motion "$1"'
    done = subprocess.run(
        ["bash", "-c", script, "bash", source], check=True, capture_output=True, text=True
    )
    return done.stdout.split()[0], done.stderr


def long_clip(path: Path, *parts: tuple[str, str, int]) -> Path:
    """Parts of a 100 s file, long enough to be sampled: source rate, filter and seconds."""
    pieces = []
    for number, (rate, vf, seconds) in enumerate(parts):
        piece = path.parent / f"{number}.mkv"
        ffmpeg("-f", "lavfi", "-i", f"testsrc=size=360x240:rate={rate}", "-vf", vf,
               "-t", seconds, "-c:v", "mpeg4", "-q:v", 2, "-r", "30000/1001", piece)  # fmt: skip
        pieces.append(f"file '{piece}'\n")
    listed = path.parent / "list"
    listed.write_text("".join(pieces))
    ffmpeg("-f", "concat", "-safe", 0, "-i", listed, "-c", "copy", path)
    return path


VIDEO_PART, FILM_PART = ("30000/1001", "null"), ("24000/1001", TELECINE)
INTERLACED_PART = ("60000/1001", INTERLEAVE)


def test_interlacing_in_one_part_is_found(tmp_path: Path) -> None:
    source = long_clip(
        tmp_path / "a.mkv", (*VIDEO_PART, 20), (*INTERLACED_PART, 20), (*VIDEO_PART, 60)
    )
    assert detect(source)[0] == "bob"


def test_video_inside_a_film_is_reported(tmp_path: Path) -> None:
    source = long_clip(tmp_path / "a.mkv", (*VIDEO_PART, 20), (*FILM_PART, 80))
    mode, said = detect(source)
    assert mode == "ivtc"
    assert "look like video, not film" in said


def test_a_film_alone_is_not_reported(tmp_path: Path) -> None:
    mode, said = detect(long_clip(tmp_path / "a.mkv", (*FILM_PART, 100)))
    assert mode == "ivtc"
    assert "note: " not in said


def test_a_small_moving_thing_before_a_still_camera_is_seen(tmp_path: Path) -> None:
    source = tmp_path / "a.mkv"
    ffmpeg("-f", "lavfi", "-i", "color=gray:s=720x480:r=60000/1001", "-f", "lavfi", "-i",
           "testsrc=s=64x64:r=60000/1001", "-filter_complex",
           f"[0][1]overlay=x='mod(n*3,600)':y=200,{INTERLEAVE}", "-frames:v", 150, "-c:v", "ffv1",
           source)  # fmt: skip
    assert detect(source)[0] == "bob"


def test_a_file_that_ends_before_its_header_says_is_reported(tmp_path: Path) -> None:
    source = long_clip(tmp_path / "a.mkv", (*VIDEO_PART, 100))
    os.truncate(source, source.stat().st_size // 20)
    mode, said = detect(source)
    assert mode == "progressive"
    assert "no pictures where motion was looked for" in said


# An ffmpeg that waits until all five parts of the file are being read, and fails when they are not.
MEETING = """
source "$1/scripts/motion.sh"
sample_starts() { echo 0 1 2 3 4; }
ffmpeg() {
    touch "$2/$BASHPID"
    for _ in $(seq 100); do
        [[ ! -e $2/late && $(ls "$2" | wc -l) == 5 ]] && cat "$2.said" && return
        sleep 0.05
    done
    touch "$2/late"
    return 1
}
"""


@pytest.mark.parametrize(
    ("call", "said", "expected"),
    [
        ("idet_totals file", "[idet] Multi frame detection: TFF: 1 BFF: 2 Progressive: 3 Undetermined: 4",
         "5 10 20 50"),
        ("cadence file tff && echo film", "\n".join(f"YDIF={0 if n % 5 == 0 else 9}" for n in range(1, 40)),
         "film"),
    ],
)  # fmt: skip
def test_the_parts_of_a_file_are_looked_at_side_by_side(
    tmp_path: Path, call: str, said: str, expected: str
) -> None:
    meeting = tmp_path / "meeting"
    meeting.mkdir()
    (tmp_path / "meeting.said").write_text(said + "\n")
    # The function gets ffmpeg's arguments, so the folder is written into it.
    script = MEETING.replace("$2", str(meeting)) + call
    done = subprocess.run(
        ["bash", "-c", script, "bash", ROOT], capture_output=True, text=True, check=False
    )
    assert done.stdout.strip() == expected, done.stderr
