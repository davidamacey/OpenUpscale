"""From raw measurements to a grade. Pure arithmetic: no database, no files but the rules, no GPU.

50 means "same as a plain resize". A measurement that failed leaves no grade; one that does not apply
(no face in the clip) is not a pass and is shown as such.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from app import schemas

RULES_FOLDER = Path(__file__).resolve().parents[1] / "grading"
# v0 has starting values. Calibration on real clips makes v1; a rules file in use is never edited.
CURRENT_VERSION = "v0"
PLAIN_RESIZE = 50
POINTS_PER_UNIT = 25
UNIT_LIMIT = 2.0
FLAGGED_CAP = 45.0
# Differences smaller than this share of a scale read as "same".
SAME_WITHIN = 0.25


@dataclass(frozen=True)
class GradeRule:
    weight: float
    scale: float
    # 1 when a larger value is better, -1 when a smaller one is.
    sign: int

    def units(self, delta: float) -> float:
        return max(-UNIT_LIMIT, min(UNIT_LIMIT, self.sign * delta / self.scale))


@dataclass(frozen=True)
class GuardRule:
    flag: schemas.GradeFlag
    # The largest change for the worse that is still harmless.
    limit: float
    sign: int

    def broken(self, delta: float) -> bool:
        return -self.sign * delta > self.limit


@dataclass(frozen=True)
class Rules:
    version: str
    grade: dict[schemas.GradeMetric, GradeRule]
    guards: dict[schemas.GradeMetric, GuardRule]

    @property
    def metrics(self) -> list[schemas.GradeMetric]:
        return [*self.grade, *self.guards]


@cache
def load_rules(version: str = CURRENT_VERSION) -> Rules:
    data = json.loads((RULES_FOLDER / f"{version}.json").read_text())
    return Rules(
        version=data["version"],
        grade={name: GradeRule(**rule) for name, rule in data["grade"].items()},
        guards={name: GuardRule(**rule) for name, rule in data["guards"].items()},
    )


def _delta(metrics: dict, name: str) -> float | None:
    return (metrics.get(name) or {}).get("delta")


def _failed(metrics: dict, name: str) -> bool:
    reading = metrics.get(name)
    return reading is not None and "delta" not in reading


def score(metrics: dict, rules: Rules) -> tuple[float | None, list[schemas.GradeFlag]]:
    """The grade, or None when it cannot be worked out, and the guards that were tripped."""
    flags = [
        rule.flag
        for name, rule in rules.guards.items()
        if (delta := _delta(metrics, name)) is not None and rule.broken(delta)
    ]
    deltas = {name: _delta(metrics, name) for name in rules.grade}
    if None in deltas.values() or any(_failed(metrics, name) for name in rules.guards):
        return None, flags
    units = sum(rule.weight * rule.units(deltas[name]) for name, rule in rules.grade.items())
    grade = max(0.0, min(100.0, PLAIN_RESIZE + POINTS_PER_UNIT * units))
    return (min(grade, FLAGGED_CAP) if flags else grade), flags


def _state(metrics: dict, name: str, rules: Rules) -> str:
    if _failed(metrics, name) or (name in rules.grade and metrics.get(name) is None):
        return "error"
    delta = _delta(metrics, name)
    if delta is None:
        return "not-applicable"
    if name in rules.guards:
        return "worse" if rules.guards[name].broken(delta) else "same"
    units = rules.grade[name].units(delta)
    if abs(units) < SAME_WITHIN:
        return "same"
    return "better" if units > 0 else "worse"


def parts(metrics: dict, rules: Rules) -> list[schemas.GradePart]:
    """One line for each measurement, in the order of the rules file. A guard that was off has none."""
    return [
        schemas.GradePart(
            name=name,
            value=(metrics.get(name) or {}).get("value"),
            baseline=(metrics.get(name) or {}).get("baseline"),
            state=_state(metrics, name, rules),
        )
        for name in rules.metrics
        if name in metrics or name in rules.grade
    ]
