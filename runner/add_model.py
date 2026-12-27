#!/usr/bin/env python3
"""Take in an upscaling model of the owner's: copy it, run the copy on a test picture, and only then keep it.

Kept are <id>.safetensors and <id>.json, which the web app reads (backend/app/services/own_models.py). Only
safetensors: the other formats are Python pickles, which can run code when they are opened.
https://github.com/chaiNNer-org/spandrel#security
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from weights import OWN, own_id

MAX_BYTES = 1 << 30
MAX_TEXT = {"name": 60, "licence": 120, "source": 500}
# Both of a DVD's sizes are no larger.
WIDTH, HEIGHT = 720, 576
# Work begins on a card with 5 GB free, and the rest of the runner needs some of it.
MAX_CARD_GB = 4.5
# The enlarged picture shrunk again, against the test picture; both from 0 to 1.
MAX_DIFFERENCE = 0.1
# Pictures a second on the test, and what the app calls that.
COSTS = ((25, "light"), (8, "medium"), (0.5, "heavy"), (0, "extreme"))


class Refused(Exception):
    """Why the model cannot be used, in words for its owner."""


def check_words(name: str, licence: str, source: str) -> None:
    for what, text in (("name", name), ("licence", licence), ("source", source)):
        if not text.strip() or len(text) > MAX_TEXT[what] or not text.isprintable():
            raise Refused(f"the {what} must be 1 to {MAX_TEXT[what]} printable characters")
    if not re.fullmatch(r"https?://[^\s\"'<>]+", source):
        raise Refused("the source must be the web address that the model came from")
    if not OWN.fullmatch(own_id(name)):
        raise Refused("the name needs a letter from a to z or a digit")


def copy(source: Path, target: Any) -> tuple[str, int]:
    """Its checksum and size, both of what was written."""
    if source.suffix.lower() != ".safetensors":
        raise Refused("only .safetensors files are taken: other formats can run code when opened")
    digest, size = hashlib.sha256(), 0
    with source.open("rb") as file:
        while part := file.read(1 << 20):
            size += len(part)
            if size > MAX_BYTES:
                raise Refused(f"the file is larger than {MAX_BYTES >> 30} GB")
            digest.update(part)
            target.write(part)
    target.flush()
    os.fsync(target.fileno())
    return digest.hexdigest(), size


def cost_of(fps: float) -> str:
    return next(cost for least, cost in COSTS if fps >= least)


def try_out(weights: Path) -> dict:
    """Load the model as a run does, and enlarge a picture with it."""
    import torch
    from engines import Own

    if not torch.cuda.is_available():
        raise Refused("trying the model needs an NVIDIA card")
    # Only what this model takes is measured below.
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    try:
        engine = Own(weights)
        down, across = torch.meshgrid(
            torch.linspace(0, 1, HEIGHT), torch.linspace(0, 1, WIDTH), indexing="ij"
        )
        waves = 0.5 + 0.3 * torch.sin(40 * across) * torch.cos(30 * down)
        picture = torch.stack((down, across, waves))[None].cuda()
        engine(picture)
        torch.cuda.synchronize()
        began = time.perf_counter()
        for _ in range(3):
            made = engine(picture)
        torch.cuda.synchronize()
        fps = 3 / (time.perf_counter() - began)
    except torch.cuda.OutOfMemoryError:
        raise Refused(f"it does not fit the card's memory at {WIDTH}x{HEIGHT}") from None
    except Exception as error:
        # Whatever a stranger's file sets off in the libraries, it is refused.
        raise Refused(f"it could not be loaded and run: {error}") from error
    scale = engine.scale
    if made.shape != (1, 3, HEIGHT * scale, WIDTH * scale) or not made.isfinite().all():
        raise Refused("it did not make a proper picture")
    small = torch.nn.functional.interpolate(made.float(), size=(HEIGHT, WIDTH), mode="area")
    if (small - picture).abs().mean().item() > MAX_DIFFERENCE:
        raise Refused("its picture does not look like the one it was given")
    used_gb = torch.cuda.max_memory_reserved() / (1 << 30)
    if used_gb > MAX_CARD_GB:
        raise Refused(
            f"it takes {used_gb:.1f} GB of graphics memory at {WIDTH}x{HEIGHT}: "
            f"{MAX_CARD_GB} is the most"
        )
    return {"architecture": engine.architecture, "scale": scale, "fps": round(fps, 2), "cost": cost_of(fps)}  # fmt: skip


def add(source: Path, store: Path, name: str, licence: str, page: str) -> str:
    """The id of the model, which is in the store then. A refused one leaves nothing there."""
    check_words(name, licence, page)
    engine = own_id(name)
    weights, about = store / f"{engine}.safetensors", store / f"{engine}.json"
    if about.exists() or weights.exists():
        raise Refused(f"there is a model {engine} already: choose another name")
    # Not under its final name: a folder of its own, so nothing sees it before it has passed.
    with tempfile.TemporaryDirectory(prefix=".adding-", dir=store) as folder:
        kept = Path(folder) / "model.safetensors"
        with kept.open("wb") as target:
            sha256, size = copy(source, target)
        found = try_out(kept)
        row = {"name": name, "licence": licence, "source": page, "sha256": sha256, "size_bytes": size}  # fmt: skip
        written = Path(folder) / "about.json"
        written.write_text(json.dumps(row | found, indent=1) + "\n")
        try:
            # A rename would replace a model that was added meanwhile.
            weights.touch(exist_ok=False)
        except FileExistsError:
            raise Refused(f"there is a model {engine} already: choose another name") from None
        try:
            kept.replace(weights)
            # Last: the model exists once this does.
            written.replace(about)
        except OSError:
            weights.unlink(missing_ok=True)
            raise
    return engine


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--store", type=Path, required=True)
    for name in MAX_TEXT:
        parser.add_argument(f"--{name}", required=True)
    args = parser.parse_args()
    try:
        engine = add(args.input, args.store, args.name, args.licence, args.source)
    except (Refused, OSError) as error:
        sys.stderr.write(f"error: the model was not added: {error}\n")
        return 1
    about = json.loads((args.store / f"{engine}.json").read_text())
    sys.stdout.write(
        f"added {engine}: {about['architecture']}, {about['scale']}x, "
        f"{about['fps']} pictures a second at {WIDTH}x{HEIGHT}\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
