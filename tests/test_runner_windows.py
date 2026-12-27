"""Windows of pictures for the models that look at several at once: nothing lost, doubled or out of order."""

import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "runner"))
import windows
from windows import SIZES, Window, fade, window_for


class Model:
    """Stands in for one: a picture is a number, and its result says so and which run made it."""

    def __init__(self) -> None:
        self.runs: list[list[int]] = []

    def __call__(self, batch: list[int]) -> list[tuple[int, float]]:
        self.runs.append(batch)
        return [(number, float(len(self.runs))) for number in batch]


def mix(before: tuple[int, float], after: tuple[int, float], share: float) -> tuple[int, float]:
    assert before[0] == after[0], "two different pictures were mixed"
    return before[0], before[1] * (1 - share) + after[1] * share


@pytest.mark.parametrize("count", [0, 1, 4, 8, 9, 10, 14, 15, 23, 100])
def test_every_picture_comes_out_once_in_order_beside_its_own_result(count: int) -> None:
    model = Model()
    made = list(windows.run(iter(range(count)), Window(9, 3), model, mix))
    assert [item for item, _ in made] == list(range(count))
    assert [result[0] for _, result in made] == list(range(count))
    assert all(len(batch) <= 9 for batch in model.runs)


def test_a_window_begins_with_the_last_pictures_of_the_one_before() -> None:
    model = Model()
    list(windows.run(iter(range(20)), Window(9, 3), model, mix))
    assert model.runs == [list(range(9)), list(range(6, 15)), list(range(12, 20))]


def test_nothing_is_run_for_pictures_that_have_their_result_already() -> None:
    model = Model()
    list(windows.run(iter(range(15)), Window(9, 3), model, mix))
    assert model.runs == [list(range(9)), list(range(6, 15))]


def test_one_window_goes_over_into_the_next_without_a_step() -> None:
    model = Model()
    made = [run for _, (_, run) in windows.run(iter(range(24)), Window(16, 8), model, mix)]
    across = made[8:16]
    assert made[:8] == [1.0] * 8
    assert made[16:] == [2.0] * 8
    assert across == sorted(across)
    assert across[0] == 1.0
    assert across[-1] == 2.0
    assert any(1 < value < 2 for value in across)


def test_only_a_window_is_read_ahead() -> None:
    read = []

    def numbers():
        for number in range(100):
            read.append(number)
            yield number

    first = next(windows.run(numbers(), Window(9, 3), Model(), mix))
    assert first[0] == 0
    assert len(read) <= 10


def test_the_fade_is_whole_at_both_ends() -> None:
    for overlap in (1, 2, 4, 8):
        shares = fade(overlap)
        assert len(shares) == overlap
        assert shares == sorted(shares)
        assert all(0 <= share <= 1 for share in shares)
    np.testing.assert_allclose(np.add(fade(8), fade(8)[::-1]), 1)


@pytest.mark.parametrize("engine", SIZES)
def test_a_window_fits_the_memory_and_has_the_length_the_model_wants(engine: str) -> None:
    lengths = [window_for(engine, width, height).size
               for width, height in ((640, 480), (1440, 1080), (1920, 1080))]  # fmt: skip
    assert lengths == sorted(lengths, reverse=True)
    assert all(length % 4 == 1 and length > 8 for length in lengths)
    assert all(window_for(engine, 1920, 1080).overlap * 2 < length for length in lengths)
