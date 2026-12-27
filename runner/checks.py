"""Whether a picture can be right."""

from __future__ import annotations

import math

# Mean brightness difference (0-255) between a frame and its upscaled copy that means a broken engine.
MAX_BRIGHTNESS_SHIFT = 25.0


def check_brightness(shift: float, number: int) -> None:
    """NVIDIA VSR has returned all-black frames without an error on some cards."""
    # Written so that "not a number" fails too.
    if not shift <= MAX_BRIGHTNESS_SHIFT:
        raise RuntimeError(
            f"frame {number}: brightness moved by {shift:.0f} of 255, engine output is wrong"
        )


# How far a faster engine may be from the model in full precision. Not to be loosened.
MIN_PSNR = 50.0
MAX_DIFFERENCE = 3
# Stands for "identical", which has no PSNR.
PERFECT = 999.0


def psnr(square_error: float) -> float:
    """Of 8-bit values, in dB. "Not a number" must not pass, and compares as false everywhere."""
    if square_error == 0:
        return PERFECT
    return 10 * math.log10(255**2 / square_error) if square_error > 0 else 0.0


class Comparison:
    """An engine's pictures against the model's own."""

    def __init__(self) -> None:
        self.pictures = 0
        self.min_psnr = PERFECT
        self.max_difference = 0

    def add(self, square_error: float, largest: float) -> None:
        self.pictures += 1
        self.min_psnr = min(self.min_psnr, psnr(square_error))
        self.max_difference = max(self.max_difference, round(largest) if largest >= 0 else 255)

    @property
    def passed(self) -> bool:
        return self.min_psnr >= MIN_PSNR and self.max_difference <= MAX_DIFFERENCE

    def report(self) -> dict:
        return {
            "passed": self.passed,
            "pictures": self.pictures,
            "min_psnr": round(self.min_psnr, 1),
            "max_difference": self.max_difference,
        }
