"""The models for photos on the card, each as the `Model` that tiles.py asks for. In PyTorch only."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import TYPE_CHECKING, Any

import cvcuda
import torch
from checks import MAX_BRIGHTNESS_SHIFT
from on_card import lanczos
from tiles import NoRoom
from weights import OWN, PHOTO_WEIGHTS, SPANDREL_WEIGHTS, keep_masks, load_described, own_file

if TYPE_CHECKING:
    import numpy as np

CATALOGUE = Path(__file__).resolve().parents[1] / "models" / "engines.tsv"
# Models that run in half precision, and how many of their first layers stay in full: so their pictures are within the
# limits of checks.py of those in full precision, on generated pictures with hard edges on an RTX A6000. webphoto takes
# 0.27 s a tile of 512 pixels instead of 0.78. The others run in full: anime6b, hfa2k and general are beyond the limits in
# half, and x4plus is off by 52 of 255 (by 17 with its first 8 of 23 blocks in full).
HALF = {
    "webphoto": 4, "public2x": 4, "text2hd": 8, "bhi-dat2": 0, "bhi-dat2-clean": 0,
    "dejpg": 0, "fbcnn": 0, "scunet": 0,
}  # fmt: skip
# For a model of the owner's: nobody has measured it.
OWN_TILE, OWN_MARGIN, OWN_MARGIN_DISCOURAGED = 512, 32, 64


def hold_to(gigabytes: float) -> None:
    """The most that PyTorch may take of the card. A tile that needs more is made smaller."""
    whole = torch.cuda.get_device_properties(0).total_memory
    torch.cuda.set_per_process_memory_fraction(min(1.0, gigabytes * 2**30 / whole))


class Plain:
    """No model: the plain resize that every model has to beat."""

    scale = 1

    def __init__(self, tile: int, margin: int) -> None:
        self.tile, self.margin = tile, margin
        self.stream = cvcuda.as_stream(torch.cuda.current_stream())

    def picture(self, rgb: Any, exact: bool) -> Any:
        return rgb

    def __call__(self, rgb: np.ndarray, scale: int, exact: bool) -> np.ndarray:
        height, width = rgb.shape[:2]
        try:
            with torch.inference_mode():
                put = torch.from_numpy(rgb).to("cuda").permute(2, 0, 1)[None].contiguous()
                made = self.picture(put, exact)
                made = lanczos(made, height * scale, width * scale, self.stream)
                return made[0].permute(1, 2, 0).cpu().numpy()
        except torch.OutOfMemoryError as error:
            full = str(error)
        # Outside the except block, whose error still holds the tile.
        torch.cuda.empty_cache()
        raise NoRoom(full)


class InFull(torch.nn.Module):
    """A layer that stays in full precision when the rest of its model runs in half."""

    def __init__(self, layer: Any) -> None:
        super().__init__()
        self.layer = layer

    def forward(self, values: Any) -> Any:
        with torch.autocast("cuda", enabled=False):
            return self.layer(values.float())


class PhotoModel(Plain):
    """A model that Spandrel reads."""

    def __init__(self, weights: Path, tile: int, margin: int, half: int | None = None) -> None:
        """half: how many of its first layers stay in full precision when the rest runs in half; None: all."""
        super().__init__(tile, margin)
        # Full precision has to mean that: by default cuDNN shortens its inputs to 10 bits on these cards.
        torch.backends.cudnn.allow_tf32 = False
        self.model = load_described(weights).to("cuda")
        if (self.model.input_channels, self.model.output_channels) != (3, 3):
            raise TypeError(f"{weights.name} does not turn a colour picture into a colour picture")
        self.scale: int = self.model.scale
        keep_masks(self.model.model, "cuda")
        self.half = half is not None
        for number in range(half or 0):
            layers = self.model.model.feats
            layers[number] = InFull(layers[number])

    def picture(self, rgb: Any, exact: bool) -> Any:
        # The weights stay in full precision, so the same model can repeat a tile that went wrong.
        for half in (True, False) if self.half and not exact else (False,):
            with torch.autocast("cuda", torch.float16, enabled=half):
                made = self.model(rgb).float()
            # Written so that "not a number" fails too.
            if (made.mean() - rgb.mean()).abs().item() * 255 <= MAX_BRIGHTNESS_SHIFT:
                return made
        raise RuntimeError("the model made a picture that is much darker or brighter than its tile")


def own_margin(model: Any) -> int:
    """For a model of the owner's, by what Spandrel says of it. Raises for one that cannot take tiles."""
    if model.tiling.name == "INTERNAL":
        raise TypeError("it has to see the whole picture at once, so it cannot enlarge photos")
    return OWN_MARGIN_DISCOURAGED if model.tiling.name == "DISCOURAGED" else OWN_MARGIN


def photo_model(name: str, models: Path, catalogue: Path = CATALOGUE) -> Plain:
    """models: the folder of the weight files. catalogue: models/engines.tsv, for the tiles that fit each model."""
    if OWN.fullmatch(name):
        own = PhotoModel(own_file(models, name), OWN_TILE, OWN_MARGIN)
        own.margin = own_margin(own.model)
        return own
    lines = catalogue.read_text().removeprefix("# ").splitlines()
    rows = {row["id"]: row for row in csv.DictReader(lines, delimiter="\t", quoting=csv.QUOTE_NONE)}
    row = rows.get(name)
    if row is None or "photo" not in row["media"].split(","):
        raise ValueError(f"not a model for photos: {name}")
    tile, margin = int(row["tile"]), int(row["margin"])
    if name == "lanczos":
        return Plain(tile, margin)
    file = (SPANDREL_WEIGHTS | PHOTO_WEIGHTS)[name]
    return PhotoModel(models / file, tile, margin, HALF.get(name))
