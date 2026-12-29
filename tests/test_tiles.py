"""A photo enlarged in tiles, with a small model on the CPU. tests/gpu/test_tiles.py does it with the real ones."""

from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "runner")]
import tiles

from photos.read import Photo

DEEP = 65535


class Small:
    """Sees `reach` pixels around each of its own, and makes up what lies outside the tile, as real models do."""

    def __init__(self, scale: int = 4, reach: int = 3, tile: int = 64, margin: int = 8) -> None:
        self.scale, self.tile, self.margin = scale, tile, margin
        self.reach = reach
        self.room = 10**9
        # A fault of the colours, in every line or in every second one.
        self.shift = np.zeros(3, np.float32)
        self.every = 1
        self.asked: list[tuple[int, int]] = []

    def __call__(self, rgb: np.ndarray, scale: int, exact: bool) -> np.ndarray:
        assert rgb.dtype == np.float32
        self.exact = exact
        self.asked.append(rgb.shape[:2])
        if max(rgb.shape) > self.room:
            raise tiles.NoRoom("the card is full")
        side = 2 * self.reach + 1
        soft = cv2.blur(rgb, (side, side), borderType=cv2.BORDER_CONSTANT)
        soft[:: self.every] += self.shift
        large = np.repeat(np.repeat(soft, self.scale, 0), self.scale, 1)
        height, width = (length * scale for length in rgb.shape[:2])
        return cv2.resize(large, (width, height), interpolation=cv2.INTER_AREA)


def never() -> bool:
    return False


def photo(pixels: np.ndarray, alpha: np.ndarray | None = None) -> Photo:
    return Photo(pixels, alpha, b"profile", ("a note",))


def noise(height: int, width: int, channels: int = 3, kind: type = np.uint8) -> np.ndarray:
    top = np.iinfo(kind).max
    return np.random.default_rng(1).integers(0, top, (height, width, channels), kind, endpoint=True)


def values(made: Photo) -> np.ndarray:
    return made.pixels.astype(int)


@pytest.mark.parametrize("size", [(200, 230), (64, 49), (48, 48), (97, 1), (3, 5)])
@pytest.mark.parametrize("scale", [2, 4])
def test_tiles_leave_no_trace(size, scale):
    source = photo(noise(*size))
    whole = tiles.enlarge(source, [Small(tile=1000)], scale, never)
    model = Small()
    made = tiles.enlarge(source, [model], scale, never)
    assert made.pixels.shape == (size[0] * scale, size[1] * scale, 3)
    assert np.abs(values(made) - values(whole)).max() <= 1
    assert max(max(asked) for asked in model.asked) <= model.tile


def test_a_margin_that_is_too_small_would_show():
    """The test above can fail: the model sees further than half the margin here."""
    source = photo(noise(200, 230))
    whole = tiles.enlarge(source, [Small(tile=1000, reach=12)], 2, never)
    made = tiles.enlarge(source, [Small(reach=12)], 2, never)
    assert np.abs(values(made) - values(whole)).max() > 1


@pytest.mark.parametrize(
    ("tile", "margin"), [(512, 32), (512, 64), (448, 32), (256, 32), (128, 32)]
)
def test_every_tile_starts_at_the_same_place_in_the_windows_of_a_model(tile, margin):
    for length in range(1, 3000, 7):
        cut = tiles.cuts(length, tile, margin, 1)
        assert {c.seen.start % 64 for c in cut} == {-margin % 64}
        assert cut[-1].seen.stop - cut[-1].seen.start <= tile
        assert sum(c.weight.sum() for c in cut) == pytest.approx(length, rel=1e-5)


def test_the_margins_of_a_chain_add_up():
    source = photo(noise(150, 150))
    chain = [Small(scale=1, tile=96), Small(tile=64)]
    whole = [Small(scale=1, tile=1000), Small(tile=1000)]
    made = tiles.enlarge(source, chain, 2, never)
    assert np.abs(values(made) - values(tiles.enlarge(source, whole, 2, never))).max() <= 1
    assert chain[0].asked == chain[1].asked
    assert max(map(max, chain[0].asked)) <= 64


def test_white_stays_white_where_tiles_overlap():
    """Parts of four tiles are added up in whole numbers there: one too much would turn it black."""
    for kind in (np.uint8, np.uint16):
        white = np.full((150, 150, 3), np.iinfo(kind).max, kind)
        made = tiles.enlarge(photo(white), [Small(reach=0)], 4, never)
        assert made.pixels.dtype == kind
        assert made.pixels.min() >= np.iinfo(kind).max - (kind == np.uint16) * 4


def test_the_colour_of_the_source_is_kept():
    down, across = np.mgrid[0:200, 0:200] / 200
    source = photo((np.stack((down, across, 1 - down), 2) * 180 + 30).astype(np.uint8))
    model = Small()
    model.shift = np.array([0.04, -0.03, 0.02], np.float32)
    made = tiles.enlarge(source, [model], 2, never)
    small = cv2.resize(made.pixels, (200, 200), interpolation=cv2.INTER_AREA)
    drift = small.astype(int) - source.pixels
    assert np.abs(drift[8:-8, 8:-8].mean((0, 1))).max() < 0.3
    assert np.abs(drift[8:-8, 8:-8]).max() <= 2


def test_a_line_at_the_edge_does_not_tint_what_is_beside_it():
    """Scans end in one, and few photos have a multiple of 8 pixels: the last square is then mostly not there."""
    pixels = np.full((90, 90, 3), 130, np.uint8)
    pixels[:, -1] = pixels[-1] = 44
    made = tiles.enlarge(photo(pixels), [Small(reach=1)], 2, never).pixels
    assert np.abs(made[:170, :170].astype(int) - 130).max() <= 2


def test_sixteen_bits_stay_sixteen_bits():
    ramp = np.linspace(0, DEEP, 300).astype(np.uint16)
    pixels = np.repeat(np.repeat(ramp[None, :, None], 40, 0), 3, 2)
    model = Small()
    made = tiles.enlarge(photo(pixels), [model], 2, never)
    assert model.exact
    assert made.pixels.dtype == np.uint16
    assert len(np.unique(made.pixels)) > 256


def test_grey_goes_in_as_colour_and_comes_out_grey():
    model = Small()
    model.shift, model.every = np.array([0.02, 0, -0.02], np.float32), 2
    source = photo(noise(90, 90, channels=1))
    made = tiles.enlarge(source, [model], 2, never)
    assert made.pixels.shape == (180, 180, 1)
    same = tiles.enlarge(photo(np.repeat(source.pixels, 3, 2)), [Small()], 2, never)
    assert np.abs(values(made)[..., 0] - values(same)[..., 0]).max() <= 1


def test_a_black_and_white_photo_kept_in_colour_gets_none():
    """Most of them are such files. A model sees no reason to leave every pixel grey."""
    model = Small()
    model.shift[0], model.every = 0.1, 2
    grey = noise(100, 90, 1)
    made = tiles.enlarge(photo(np.repeat(grey, 3, 2)), [model], 2, never).pixels
    assert made.shape == (200, 180, 3)
    assert (made == made[:, :, :1]).all()
    nearly = np.repeat(grey, 3, 2)
    nearly[50, 50] = 200, 100, 100
    made = tiles.enlarge(photo(nearly), [model], 2, never).pixels
    assert (made != made[:, :, :1]).any()


def test_transparency_is_resized_and_everything_else_is_handed_on():
    alpha = np.zeros((60, 80), np.uint8)
    alpha[20:40, 20:60] = 255
    made = tiles.enlarge(photo(noise(60, 80), alpha), [Small()], 2, never)
    assert made.alpha is not None
    assert (made.alpha.shape, made.alpha.dtype) == ((120, 160), np.uint8)
    assert (made.alpha[60, 80], made.alpha[2, 2]) == (255, 0)
    assert (made.profile, made.notes) == (b"profile", ("a note",))


def test_a_full_card_gets_smaller_tiles():
    source = photo(noise(300, 300))
    model = Small(tile=512, margin=16)
    model.room = 150
    made = tiles.enlarge(source, [model], 2, never)
    assert max(model.asked[0]) > 150
    assert max(model.asked[-1]) <= 128
    whole = tiles.enlarge(source, [Small(tile=1000)], 2, never)
    assert np.abs(values(made) - values(whole)).max() <= 1


def test_a_card_without_room_for_the_smallest_tile_is_said():
    model = Small(tile=512, margin=16)
    model.room = 50
    with pytest.raises(tiles.NoRoom):
        tiles.enlarge(photo(noise(300, 300)), [model], 2, never)
    assert max(model.asked[-1]) <= 128


def test_it_stops_between_two_tiles():
    model = Small()
    with pytest.raises(tiles.Stopped):
        tiles.enlarge(photo(noise(200, 200)), [model], 2, lambda: len(model.asked) == 3)
    assert len(model.asked) == 3
