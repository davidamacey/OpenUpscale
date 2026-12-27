"""An engine that proves itself: its first pictures are compared with the model in full precision.

If a picture is too far off, the next engine in the list takes over, from that picture on.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import torch
from checks import Comparison

if TYPE_CHECKING:
    from collections.abc import Callable

LOG = logging.getLogger("openupscale.runner")
# A picture with less contrast than this, such as a fade from black, proves nothing.
FLAT = 0.02


def compare(got: Any, want: Any) -> tuple[float, float]:
    """Mean squared error, and the largest difference of the finished 8-bit values; both on 0 to 255."""
    got, want = (picture.float().clamp(0, 1) * 255 for picture in (got, want))
    square = (got - want).square().mean()
    largest = (got.round() - want.round()).abs().max()
    return tuple(torch.stack((square, largest)).tolist())


class Checked:
    def __init__(
        self,
        choices: list[tuple[str, Callable[[], Any]]],
        reference: Callable[[], Any],
        pictures: int,
    ) -> None:
        """choices: engines by name, best first. reference: the model itself, in full precision, which is
        also the last resort. pictures: how many to compare; 0 compares every one."""
        self._choices = list(choices)
        self._reference = reference()
        self._engine: Any = None
        self._every = pictures == 0
        self._pictures = pictures
        self.reasons: list[str] = []
        self.comparison = Comparison()
        self._next()

    @property
    def route(self) -> str:
        return self._engine.route

    def _next(self) -> None:
        self.comparison = Comparison()
        while self._choices:
            name, make = self._choices.pop(0)
            try:
                self._engine = make()
            except (RuntimeError, OSError) as error:
                self._refuse(name, str(error))
            else:
                self._left = self._pictures
                return
        self._engine = self._reference
        self._left = 0
        self._every = False

    def _refuse(self, name: str, why: str) -> None:
        self.reasons.append(f"{name}: {why}")
        LOG.warning("cannot use %s", self.reasons[-1])

    def _record(self) -> None:
        if hasattr(self._engine, "plan"):
            self._engine.plan.record(self.comparison.report())

    def __call__(self, rgb: Any) -> Any:
        if not self._left and not self._every:
            return self._engine(rgb)
        while True:
            out = self._engine(rgb)
            if self._engine is self._reference or rgb.std() < FLAT:
                return out
            try:
                self.comparison.add(*compare(out, self._reference(rgb)))
            except torch.OutOfMemoryError:
                self._refuse(self.route, "no room on the card to check it")
                # Nothing is recorded: with more memory free it may pass.
                self._engine = out = None
                torch.cuda.empty_cache()
                self._next()
                continue
            if self.comparison.passed:
                break
            self._record()
            self._refuse(
                self.route, f"a picture is too far from the model's: {self.comparison.report()}"
            )
            self._next()
        self._left -= 1
        if self._left == 0:
            self._record()
            # The model in full precision needs more memory than the engine: give it back.
            self._reference = None
            torch.cuda.empty_cache()
        return out
