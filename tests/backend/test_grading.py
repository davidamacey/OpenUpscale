"""The arithmetic of the AI grade and of its agreement with the owner."""

from __future__ import annotations

import time
from collections import namedtuple

import pytest
from app.repositories import grades
from app.services import agreement, grading
from conftest import readings
from sqlalchemy import text

RULES = grading.load_rules()
Row = namedtuple(
    "Row", "source_kind held_out clip root path engine rank severe grade flags metrics"
)


def worse(name: str, times: float) -> dict:
    """A guard moved for the worse by so many times its limit."""
    rule = RULES.guards[name]
    return {"value": 0.0, "baseline": 1.0, "delta": -rule.sign * rule.limit * times}


def test_the_rules_cover_every_measurement_and_their_weights_add_up():
    assert RULES.version == grading.CURRENT_VERSION
    assert sum(rule.weight for rule in RULES.grade.values()) == pytest.approx(1)
    assert set(RULES.grade) == {"blockiness", "sharpness", "arniqa", "uvq"}
    assert len({rule.flag for rule in RULES.guards.values()}) == len(RULES.guards) == 6
    assert all(rule.scale > 0 for rule in RULES.grade.values())
    assert all(rule.limit > 0 for rule in RULES.guards.values())


def test_a_plain_resize_is_50_without_flags():
    assert grading.score(readings(0.0), RULES) == (50, [])
    assert {part.state for part in grading.parts(readings(0.0), RULES)} == {"same"}


@pytest.mark.parametrize("name", RULES.grade)
def test_each_part_moves_the_grade_its_own_way_and_no_further_than_its_weight(name):
    rule = RULES.grade[name]
    one = {"value": 0, "baseline": 0, "delta": rule.sign * rule.scale}
    grade, _ = grading.score(readings(**{name: one}), RULES)
    assert grade == pytest.approx(50 + 25 * rule.weight)
    huge = {**one, "delta": -one["delta"] * 1000}
    grade, _ = grading.score(readings(**{name: huge}), RULES)
    assert grade == pytest.approx(50 - 50 * rule.weight)


@pytest.mark.parametrize("name", RULES.guards)
def test_a_guard_past_its_limit_flags_and_holds_the_grade_below_a_plain_resize(name):
    best = {
        key: {"value": 0, "baseline": 0, "delta": rule.sign * rule.scale * 9}
        for key, rule in RULES.grade.items()
    }
    assert grading.score(readings(**best), RULES) == (100, [])
    assert grading.score(readings(**best, **{name: worse(name, 0.99)}), RULES) == (100, [])
    assert grading.score(readings(**best, **{name: worse(name, 1.01)}), RULES) == (
        45,
        [RULES.guards[name].flag],
    )


def test_a_broken_measurement_leaves_no_grade():
    for name in ("uvq", "halo"):
        broken = readings(**{name: {"error": "RuntimeError"}})
        assert grading.score(broken, RULES)[0] is None
        assert {p.name: p.state for p in grading.parts(broken, RULES)}[name] == "error"


def test_no_face_or_text_is_not_applicable_and_not_a_pass():
    found = readings(faces=None, lettering=None)
    assert grading.score(found, RULES) == (50, [])
    states = {part.name: part.state for part in grading.parts(found, RULES)}
    assert (states["faces"], states["lettering"]) == ("not-applicable", "not-applicable")
    del found["faces"]
    assert "faces" not in {part.name for part in grading.parts(found, RULES)}


def judged(clip: int, marks: list[tuple], title: str = "Show", kind: str = "film") -> list[Row]:
    """marks: (engine, rank, grade), optionally (..., severe, flags)."""
    rows = []
    for engine, rank, grade, *rest in marks:
        severe, flags = rest or (False, [])
        rows.append(
            Row(kind, True, clip, "tv", f"{title}/{clip}.mkv", engine, rank, severe, grade, flags,
                readings(0.0))
        )  # fmt: skip
    return rows


def test_pair_agreement_on_known_rankings():
    perfect = judged(1, [("a", 1, 80), ("b", 2, 60), ("c", 3, 40)])
    assert agreement.clip_agreement(perfect, lambda r: r.grade) == (1.0, 3)
    reversed_ = judged(1, [("a", 3, 80), ("b", 2, 60), ("c", 1, 40)])
    assert agreement.clip_agreement(reversed_, lambda r: r.grade) == (0.0, 3)
    tied_grade = judged(1, [("a", 1, 45), ("b", 2, 45)])
    assert agreement.clip_agreement(tied_grade, lambda r: r.grade) == (0.5, 1)
    tied_rank = judged(1, [("a", 1, 80), ("b", 1, 45)])
    assert agreement.clip_agreement(tied_rank, lambda r: r.grade) is None


def test_one_clip_has_a_figure_but_no_range_and_no_trust():
    found = agreement.measure(judged(1, [("a", 1, 80), ("b", 2, 60)]))
    assert (found.agreement, found.pairs, found.clips, found.titles) == (1.0, 1, 1, 1)
    assert (found.low, found.high, found.trusted) == (None, None, False)
    assert agreement.measure([]).agreement is None


def test_the_range_comes_from_titles_not_clips():
    low, high = agreement.bootstrap_range([[1.0] * 50, [0.0] * 50])
    assert (low, high) == (0.0, 1.0)
    assert agreement.bootstrap_range([[0.8], [0.8], [0.8]]) == pytest.approx((0.8, 0.8))


def trustworthy(clips: int = 24, titles: int = 8, severe: int = 12) -> list[Row]:
    """The grade is always right, and the winner changes so that no simple rule can be."""
    rows = []
    for clip in range(clips):
        first, second = ("a", "b") if clip % 2 else ("b", "a")
        bad = clip < severe
        rows += judged(
            clip,
            [(first, 1, 80), (second, 2, 45, bad, ["halo"] if bad else [])],
            title=f"Show {clip % titles}",
        )
    return rows


def test_trust_needs_every_condition():
    assert agreement.measure(trustworthy()).trusted
    assert not agreement.measure(trustworthy(clips=23)).trusted
    assert not agreement.measure(trustworthy(titles=7)).trusted
    assert not agreement.measure(trustworthy(severe=9)).trusted
    unflagged = [row._replace(flags=[]) for row in trustworthy()]
    assert not agreement.measure(unflagged).trusted
    one_winner = [row._replace(engine="a" if row.rank == 1 else "b") for row in trustworthy()]
    assert not agreement.measure(one_winner).trusted, "always the usual winner does as well"


def test_trust_is_worked_out_in_time_for_thousands_of_clips():
    rows = trustworthy(clips=6000)
    began = time.process_time()
    assert agreement.measure(rows).trusted
    # 0.2 s; going over every rank for each comparison took 8.
    assert time.process_time() - began < 2


def test_the_results_do_not_read_the_measurements(context):
    assert "metrics" not in str(grades.graded_query("v0"))


def test_queries_use_their_indexes(context):
    with context.sessions() as session:
        for query in (
            grades.of_round_query(1),
            grades.judged_query("v0"),
            grades.graded_query("v0"),
        ):
            sql = query.compile(session.bind, compile_kwargs={"literal_binds": True})
            plan = [row[3] for row in session.execute(text(f"EXPLAIN QUERY PLAN {sql}"))]
            steps = [step for step in plan if step.startswith(("SCAN", "SEARCH"))]
            assert len(steps) >= 3
            assert not [step for step in steps if step.startswith("SCAN")], plan
