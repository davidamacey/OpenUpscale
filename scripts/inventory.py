#!/usr/bin/env python3
"""Read-only inventory of a video library: one ffprobe per file, a CSV and a Markdown summary.

Usage: scripts/inventory.py NAME=/path/to/folder [NAME=/path ...] [--jobs 6]
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import subprocess
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

LOG = logging.getLogger("inventory")
VIDEO = {
    ".avi", ".mkv", ".mp4", ".m4v", ".mov", ".mpg", ".mpeg", ".ts", ".vob", ".wmv", ".iso",
    ".3gp", ".mts", ".m2ts", ".dv", ".mod", ".tod", ".flv", ".asf", ".webm", ".m2v",
}  # fmt: skip
FIELDS = [
    "library", "title", "path", "container", "video", "width", "height", "sar", "rotation", "fps",
    "nominal_fps", "field_order", "transfer", "audio", "audio_tracks", "subtitle_tracks", "minutes", "mbps",
    "size_gb", "class", "global_motion",
]  # fmt: skip
CLASSES = ["low (under 400 lines)", "SD", "720p", "1080p", "4K", "no video", "unreadable"]


def size_class(width: int, height: int) -> str:
    """Class a picture by the larger of its two dimensions' demands, so letterboxing does not count.
    An upright phone video counts as the same picture lying down."""
    width, height = max(width, height), min(width, height)
    if width >= 3200 or height >= 1800:
        return "4K"
    if width >= 1700 or height >= 1000:
        return "1080p"
    if width >= 1200 or height >= 700:
        return "720p"
    if height < 400 and width < 700:
        return "low (under 400 lines)"
    return "SD"


def frame_rate(text: str) -> float:
    top, _, bottom = text.partition("/")
    try:
        return round(float(top) / float(bottom or 1), 3)
    except (ValueError, ZeroDivisionError):
        return 0.0


def rotation(stream: dict) -> int:
    """Degrees a player turns the picture."""
    turns = (data["rotation"] for data in stream.get("side_data_list", []) if "rotation" in data)
    return next(turns, 0)


def global_motion(path: Path, seconds: float) -> str:
    """Whether MPEG-4 pictures with global motion (S-VOPs), which NVIDIA's decoder shows wrongly, are among a few
    seconds at eight places. The runner reads the whole file before it decides; this is only a count."""
    places = ",".join(f"{seconds * part / 8:.0f}%+4" for part in range(8))
    out = subprocess.run(
        ["ffprobe", "-v", "quiet", "-select_streams", "v:0", "-read_intervals", places,
         "-show_entries", "frame=pict_type", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, timeout=600, check=False,
    )  # fmt: skip
    return "yes" if "S" in out.stdout else "none seen"


def probe(library: str, root: Path, path: Path) -> dict[str, object]:
    """Describe one file. A file ffprobe cannot read is reported, never skipped."""
    relative = path.relative_to(root)
    size = path.stat().st_size
    row: dict[str, object] = dict.fromkeys(FIELDS, "")
    row.update(
        library=library,
        title=relative.parts[0],
        path=str(relative),
        container=path.suffix.lower().lstrip("."),
        size_gb=round(size / 1e9, 3),
    )
    row["class"] = "unreadable"
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
            capture_output=True, text=True, errors="replace", timeout=120, check=True,
        )  # fmt: skip
        data = json.loads(out.stdout)
    except (subprocess.SubprocessError, json.JSONDecodeError) as error:
        LOG.warning("cannot read %s: %s", relative, error)
        return row
    streams = data.get("streams", [])
    pictures = [
        s for s in streams
        if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")
    ]  # fmt: skip
    if not pictures or not pictures[0].get("width"):
        row["class"] = "no video" if streams else "unreadable"
        return row
    video = pictures[0]
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    seconds = float(data.get("format", {}).get("duration") or 0)
    row.update(
        video=video.get("codec_name", ""),
        width=video["width"],
        height=video["height"],
        sar=video.get("sample_aspect_ratio", ""),
        rotation=rotation(video),
        # The two rates differ where the time between frames varies, as phones record.
        fps=frame_rate(video.get("avg_frame_rate", "")),
        nominal_fps=frame_rate(video.get("r_frame_rate", "")),
        field_order=video.get("field_order", ""),
        transfer=video.get("color_transfer", ""),
        audio=audio[0].get("codec_name", "") if audio else "",
        audio_tracks=len(audio),
        subtitle_tracks=sum(s.get("codec_type") == "subtitle" for s in streams),
        minutes=round(seconds / 60, 2),
        mbps=round(size * 8 / seconds / 1e6, 2) if seconds else "",
    )
    row["class"] = size_class(video["width"], video["height"])
    if row["video"] == "mpeg4":
        row["global_motion"] = global_motion(path, seconds)
    return row


def common(rows: list[dict[str, object]], key: str, count: int = 1) -> str:
    values = Counter(str(row[key]) for row in rows if row[key] != "")
    return ", ".join(value for value, _ in values.most_common(count))


def table(header: list[str], lines: list[list[object]]) -> str:
    out = [header, ["---"] * len(header), *lines]
    return "\n".join("| " + " | ".join(str(cell) or "-" for cell in line) + " |" for line in out)


def summary(rows: list[dict[str, object]]) -> str:
    text = ["# Library inventory", "", "Generated by `scripts/inventory.py`. Do not edit."]
    by_library: dict[str, list[dict[str, object]]] = defaultdict(list)
    for row in rows:
        by_library[str(row["library"])].append(row)
    for library, files in by_library.items():
        hours = sum(float(row["minutes"] or 0) for row in files) / 60
        gigabytes = sum(float(row["size_gb"]) for row in files)
        text += ["", f"## {library}", ""]
        text += [f"{len(files)} video files, {hours:.0f} hours, {gigabytes:.0f} GB.", ""]
        classes = Counter(str(row["class"]) for row in files)
        class_lines = []
        for name in CLASSES:
            if classes[name]:
                group = [row for row in files if row["class"] == name]
                run = sum(float(row["minutes"] or 0) for row in group) / 60
                class_lines.append([name, classes[name], f"{run:.0f}"])
        text += [table(["Picture", "Files", "Hours"], class_lines), ""]
        for key, label in (
            ("container", "Container"),
            ("video", "Video codec"),
            ("audio", "Audio"),
        ):
            counts = Counter(str(row[key]) or "none" for row in files).most_common()
            text.append(f"- {label}: " + ", ".join(f"{name} {n}" for name, n in counts))
        titles: dict[str, list[dict[str, object]]] = defaultdict(list)
        for row in files:
            titles[str(row["title"])].append(row)
        title_lines = []
        for title, group in sorted(titles.items(), key=lambda item: item[0].lower()):
            sizes = Counter(f"{r['width']}x{r['height']}" for r in group if r["width"])
            title_lines.append([
                title.replace("|", "/"), len(group), common(group, "class"),
                ", ".join(name for name, _ in sizes.most_common(2)), len(sizes),
                common(group, "video", 2), common(group, "fps"), common(group, "mbps"),
            ])  # fmt: skip
        header = ["Title", "Files", "Class", "Main sizes", "Sizes", "Codec", "FPS", "Mbps"]
        text += ["", table(header, title_lines)]
    return "\n".join(text) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("libraries", nargs="+", metavar="NAME=FOLDER")
    parser.add_argument("--jobs", type=int, default=6)
    parser.add_argument("--csv", type=Path, default=Path("results/inventory/files.csv"))
    parser.add_argument("--summary", type=Path, default=Path("results/inventory/summary.md"))
    args = parser.parse_args()
    logging.basicConfig(format="%(levelname)s: %(message)s")

    work: list[tuple[str, Path, Path]] = []
    for item in args.libraries:
        name, _, folder = item.partition("=")
        root = Path(folder).resolve()
        if not folder or not root.is_dir():
            parser.error(f"not NAME=FOLDER: {item}")
        for output in (args.csv, args.summary):
            if output.resolve().is_relative_to(root):
                parser.error(f"output must not be inside a library: {output}")
        work += [
            (name, root, path)
            for path in sorted(root.rglob("*"))
            # "._" files are macOS metadata that carry a video extension.
            if path.suffix.lower() in VIDEO and path.is_file() and not path.name.startswith("._")
        ]
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        rows = list(pool.map(lambda item: probe(*item), work))

    args.csv.parent.mkdir(parents=True, exist_ok=True)
    with args.csv.open("w", newline="", encoding="utf8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    args.summary.parent.mkdir(parents=True, exist_ok=True)
    args.summary.write_text(summary(rows), encoding="utf8")


if __name__ == "__main__":
    main()
