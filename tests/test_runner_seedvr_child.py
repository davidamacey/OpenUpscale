"""What goes between the runner and SeedVR2's own program. No torch and no graphics card."""

import io
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runner"))
from seedvr_child import read_exactly, serve

SIZE = 6


class Pipe(io.BytesIO):
    """Gives a few bytes at a time, as a pipe may."""

    def readinto(self, buffer: memoryview) -> int:
        return super().readinto(buffer[:4])


def message(*pictures: bytes) -> bytes:
    return len(pictures).to_bytes(4, "little") + b"".join(pictures)


def test_a_read_goes_on_until_it_has_everything() -> None:
    source = Pipe(b"0123456789")
    assert read_exactly(source, 9) == b"012345678"
    assert read_exactly(source, 9) == b"9"


def test_every_window_is_answered_until_the_input_ends() -> None:
    source, target, seen = (
        Pipe(message(b"a" * SIZE, b"b" * SIZE) + message(b"c" * SIZE)),
        io.BytesIO(),
        [],
    )

    def restore(data: bytearray) -> bytes:
        seen.append(len(data) // SIZE)
        return bytes(data).upper()

    serve(source, target, SIZE, restore)
    assert seen == [2, 1]
    assert target.getvalue() == b"A" * SIZE + b"B" * SIZE + b"C" * SIZE


def test_a_window_that_was_cut_off_is_not_run() -> None:
    target = io.BytesIO()
    serve(Pipe(message(b"a" * SIZE, b"b" * SIZE)[:-1]), target, SIZE, bytes)
    assert target.getvalue() == b""


def test_a_wrong_number_of_pictures_is_an_error() -> None:
    with pytest.raises(RuntimeError, match="2 pictures became 1"):
        serve(Pipe(message(b"a" * SIZE, b"b" * SIZE)), io.BytesIO(), SIZE, lambda d: d[:SIZE])
