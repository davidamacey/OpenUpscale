"""The store of built engines and the picture check, with stand-ins for TensorRT. No GPU."""

import json
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runner"))
from checks import Comparison
from plans import Plan, Refused, file_hash

GOOD = {"passed": True, "pictures": 8}
BAD = {"passed": False, "pictures": 1, "max_difference": 9}


def plan(store: Path, **changes: str) -> Plan:
    names = {"weights": "a" * 64, "build": "trt11 cuda12 RTX A6000 fp16", **changes}
    return Plan(store, **names)


class Builder:
    def __init__(self, seconds: float = 0) -> None:
        self.calls = 0
        self.seconds = seconds

    def __call__(self) -> bytes:
        self.calls += 1
        time.sleep(self.seconds)
        return b"engine"


def test_an_engine_is_built_once(tmp_path: Path) -> None:
    build = Builder()
    assert [plan(tmp_path).load(build) for _ in range(3)] == [b"engine"] * 3
    assert build.calls == 1
    about = json.loads(plan(tmp_path).about.read_text())
    assert about["weights"] == "a" * 64
    assert about["build"] == "trt11 cuda12 RTX A6000 fp16"


@pytest.mark.parametrize("change", [{"weights": "b" * 64}, {"build": "trt12 cuda12 RTX A6000 fp16"},
                                    {"build": "trt11 cuda12 RTX 3080 Ti fp16"}])  # fmt: skip
def test_other_weights_card_or_version_need_another_engine(tmp_path: Path, change: dict) -> None:
    build = Builder()
    plan(tmp_path).load(build)
    plan(tmp_path, **change).load(build)
    assert build.calls == 2


def test_two_workers_at_once_build_one_engine(tmp_path: Path) -> None:
    build = Builder(seconds=0.3)
    workers = [threading.Thread(target=plan(tmp_path).load, args=(build,)) for _ in range(3)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    assert build.calls == 1


def test_a_damaged_engine_is_built_again(tmp_path: Path) -> None:
    build = Builder()
    plan(tmp_path).load(build)
    plan(tmp_path).file.write_bytes(b"eng")
    assert plan(tmp_path).load(build) == b"engine"
    assert build.calls == 2


def test_a_failed_build_leaves_nothing_behind(tmp_path: Path) -> None:
    def broken() -> bytes:
        raise RuntimeError("no memory")

    with pytest.raises(RuntimeError, match="no memory"):
        plan(tmp_path).load(broken)
    assert {path.suffix for path in plan(tmp_path).file.parent.iterdir()} == {".lock"}


def test_an_engine_with_wrong_pictures_is_deleted_and_stays_refused(tmp_path: Path) -> None:
    build = Builder()
    plan(tmp_path).load(build)
    plan(tmp_path).record(GOOD)
    assert plan(tmp_path).load(build) == b"engine"
    plan(tmp_path).record(BAD)
    assert not plan(tmp_path).file.exists()
    with pytest.raises(Refused, match="'max_difference': 9"):
        plan(tmp_path).load(build)
    assert build.calls == 1


def test_the_hash_is_the_one_in_the_manifest(tmp_path: Path) -> None:
    weights = tmp_path / "w"
    weights.write_bytes(b"weights")
    assert file_hash(weights).startswith("9a129038d9a00aed")


@pytest.mark.parametrize(
    ("square_error", "largest", "passed"),
    [
        (0.0, 0.0, True),
        (0.65, 3.0, True),  # 50.0 dB
        (0.66, 3.0, False),
        (0.1, 4.0, False),
        (float("nan"), 0.0, False),
        (0.1, float("nan"), False),
    ],
)
def test_the_limits_of_the_picture_check(square_error: float, largest: float, passed: bool) -> None:
    comparison = Comparison()
    comparison.add(0.0, 0.0)
    comparison.add(square_error, largest)
    comparison.add(0.0, 0.0)
    assert comparison.passed is passed
    assert comparison.report()["pictures"] == 3
