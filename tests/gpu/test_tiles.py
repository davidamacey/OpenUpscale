"""The models for photos on a card: precision, seams, colour and memory. Runs in the runner image: scripts/gpu_tests.sh"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest
import torch
from checked import compare
from checks import Comparison

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import photo_models
import tiles

from photos.read import Photo

MODELS = Path("/models")
ROWS = csv.DictReader(
    (ROOT / "models" / "engines.tsv").read_text().removeprefix("# ").splitlines(),
    delimiter="\t", quoting=csv.QUOTE_NONE,
)  # fmt: skip
OFFERED = [row["id"] for row in ROWS if "photo" in row["media"].split(",")]
# The mean step between neighbours along a border, against that beside it.
MAX_STEP = 1.1
# In a soft sky, in steps of 8 bits: far less than can be seen.
MAX_EXCESS = 0.1
# Of the mean colours of squares of 64 pixels, as CIE76, which is never kinder than CIEDE2000 on soft colours.
MAX_DRIFT = 3.0


@pytest.fixture(autouse=True)
def held() -> None:
    photo_models.hold_to(3)
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()


def detailed(seed: int, side: int = 512) -> np.ndarray:
    """Texture, letters and a dark bar: hard edges are what half precision gets wrong first."""
    noise = np.random.default_rng(seed).random((side, side, 3), np.float32)
    made = sum(cv2.GaussianBlur(noise, (0, 0), s) * w for s, w in ((1, 0.5), (4, 3), (20, 12)))
    made = (made - made.min()) / (made.max() - made.min())
    cv2.putText(made, "Hello 42", (60, side // 2), 0, 3, (1, 1, 1), 8)
    made[side // 2 + 40 : side // 2 + 80] = 0.02
    return made


def sky(height: int, width: int) -> np.ndarray:
    down, across = np.mgrid[0:height, 0:width].astype(np.float32)
    return np.stack((90 + 0.05 * down, 130 + 0.04 * across, 210 - 0.03 * down), 2)


def grainy(height: int, width: int) -> np.ndarray:
    return 128 + np.random.default_rng(3).normal(0, 10, (height, width, 3)).astype(np.float32)


@pytest.mark.parametrize("name", sorted(photo_models.HALF))
def test_half_precision_makes_the_pictures_of_full_precision(name):
    model = photo_models.photo_model(name, MODELS)
    found = Comparison()
    for seed in range(6):
        fast, full = (
            model(detailed(seed, model.tile), model.scale, exact) for exact in (False, True)
        )
        found.add(*compare(torch.from_numpy(fast), torch.from_numpy(full)))
    assert found.passed, found.report()


def steps(made: np.ndarray, borders: list[int]) -> tuple[float, float]:
    """Along the lines where a tile begins or ends to count: the mean step to the next line, as a share of that of the
    lines around them; and by how much the largest one exceeds the largest around them."""
    step = np.abs(np.diff(made.astype(np.float32), axis=0)).mean((1, 2))
    around = [np.r_[step[at - 60 : at - 10], step[at + 10 : at + 60]] for at in borders]
    along = [step[at - 4 : at + 4] for at in borders]
    excess = max(a.max() - b.max() for a, b in zip(along, around, strict=True))
    return float(np.mean(np.concatenate(along)) / np.mean(np.concatenate(around))), float(excess)


@pytest.mark.parametrize("name", OFFERED)
@pytest.mark.parametrize("picture", [sky, grainy])
def test_no_seams_and_no_drift_with_a_real_model(name, picture):
    height, width = 1000, 700
    # The sky in 16 bits: in 8 its steps are the rounding's.
    deep = picture is sky
    source = picture(height, width).clip(0, 255) * (257 if deep else 1)
    source = source.round().astype(np.uint16 if deep else np.uint8)
    unit = np.iinfo(source.dtype).max / 255
    model = photo_models.photo_model(name, MODELS)
    scale = 1 if model.scale == 1 else 2
    made = tiles.enlarge(Photo(source, None, None, ()), [model], scale, lambda: False).pixels
    cut = tiles.cuts(height, model.tile, model.margin, scale)
    half = model.margin // 2
    borders = [(c.seen.stop - model.margin + by) * scale for c in cut[:-1] for by in (-half, half)]
    share, excess = steps(made / unit, borders)
    assert share <= MAX_STEP
    if deep:
        assert excess <= MAX_EXCESS

    def colours(photo: np.ndarray) -> np.ndarray:
        size = (width // 64, height // 64)
        small = cv2.resize(
            (photo / unit / 255).astype(np.float32), size, interpolation=cv2.INTER_AREA
        )
        return cv2.cvtColor(small, cv2.COLOR_RGB2LAB)

    assert np.linalg.norm(colours(made) - colours(source), axis=2).max() <= MAX_DRIFT
    assert torch.cuda.max_memory_reserved() <= 3 * 2**30


def test_a_tile_that_does_not_fit_is_said_and_the_next_one_works():
    model = photo_models.photo_model("x4plus", MODELS)
    # A gigabyte more than the process holds already: what tests before this one left is not the same in every run.
    torch.cuda.empty_cache()
    photo_models.hold_to(torch.cuda.memory_reserved() / 2**30 + 1)
    with pytest.raises(tiles.NoRoom):
        model(np.zeros((1024, 1024, 3), np.float32), 2, False)
    grey = np.full((128, 128, 3), 0.5, np.float32)
    assert model(grey, 2, False).shape == (256, 256, 3)


def test_a_black_picture_is_refused_and_a_failure_in_half_precision_repeated(monkeypatch):
    model = photo_models.photo_model("scunet", MODELS)
    grey = np.full((128, 128, 3), 0.5, np.float32)
    real, asked = model.model, []

    def broken_in_half(rgb: torch.Tensor) -> torch.Tensor:
        asked.append(torch.is_autocast_enabled())
        return real(rgb) * (float("nan") if asked[-1] else 1)

    monkeypatch.setattr(model, "model", broken_in_half)
    assert abs(model(grey, 1, False).mean() - 0.5) < 0.05
    assert asked == [True, False]
    monkeypatch.setattr(model, "model", lambda rgb: real(rgb) * 0)
    with pytest.raises(RuntimeError, match="darker"):
        model(grey, 1, False)


def test_the_kept_masks_change_nothing_and_follow_the_size():
    model = photo_models.photo_model("bhi-dat2", MODELS)
    plain = photo_models.load_described(MODELS / "4xBHI_dat2_real.safetensors").to("cuda")
    for side in (96, 128, 96):
        rgb = torch.from_numpy(detailed(1, side)).cuda().permute(2, 0, 1)[None].contiguous()
        assert torch.equal(model.model(rgb), plain(rgb))


def test_a_model_for_videos_is_refused():
    with pytest.raises(ValueError, match="not a model for photos"):
        photo_models.photo_model("vsr", MODELS)
