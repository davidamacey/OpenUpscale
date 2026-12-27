"""The app offers every model the manifest says the runner has."""

from pathlib import Path

from app.services.engines import catalogue

MANIFEST = Path(__file__).parents[2] / "models" / "manifest.tsv"


def test_every_core_model_can_be_chosen_in_the_app():
    rows = [
        line.split("\t")
        for line in MANIFEST.read_text().splitlines()
        if line and not line.startswith("#")
    ]
    core = {name for name, group, *_ in rows if group == "core"}
    assert core
    assert core - set(catalogue()) == set()
