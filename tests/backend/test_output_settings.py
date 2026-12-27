"""How the finished file is written: what can be chosen, what is refused, and what the script is told."""

from __future__ import annotations

import json
from uuid import UUID

import pytest
from app.models import utcnow
from app.repositories import jobs as repo
from app.repositories import state
from app.worker import heartbeat, process, upscale
from conftest import job_body
from test_worker_jobs import published, submit

DEFAULTS = {
    "codec": "hevc", "quality": "balanced", "bit_depth": 8, "container": "mkv", "audio": "copy",
}  # fmt: skip


def choices(client, name: str) -> dict:
    return {item["value"]: item for item in client.get("/api/options").json()[name]}


def test_the_defaults_are_todays_file(client):
    assert submit(client)["output_settings"] == DEFAULTS
    options = client.get("/api/options").json()
    names = {"codecs": "codec", "qualities": "quality", "bit_depths": "bit_depth",
             "containers": "container", "audio": "audio"}  # fmt: skip
    chosen = {
        field: next(item["value"] for item in options[name] if item["default"])
        for name, field in names.items()
    }
    assert chosen == DEFAULTS


def test_every_choice_of_the_contract_has_a_label(client):
    contract = client.get("/api/openapi.json").json()["components"]["schemas"]
    options = client.get("/api/options").json()
    for name, (schema, field) in {
        "codecs": ("OutputSettings", "codec"),
        "qualities": ("OutputSettings", "quality"),
        "bit_depths": ("OutputSettings", "bit_depth"),
        "containers": ("OutputSettings", "container"),
        "audio": ("OutputSettings", "audio"),
        "heights": ("RoundRequest", "height"),
        "motions": ("RoundRequest", "motion"),
        "source_kinds": ("RoundRequest", "source_kind"),
        "round_statuses": ("RoundSummary", "status"),
        "job_statuses": ("Job", "status"),
    }.items():
        assert [item["value"] for item in options[name]] == contract[schema]["properties"][field][
            "enum"
        ], name
        assert all(item["label"] for item in options[name])


@pytest.mark.parametrize(
    ("chosen", "message"),
    [
        ({"codec": "h264", "bit_depth": 10}, "H.264 has no 10-bit"),
        ({"codec": "mpeg2"}, "codec"),
        ({"container": "avi"}, "container"),
        ({"quality": 12}, "quality"),
        ({"bit_depth": 12}, "bit_depth"),
    ],
)
def test_what_cannot_work_is_refused_before_it_is_queued(client, queue, chosen, message):
    body = job_body("Show/one.mkv", output_settings=chosen)
    answer = client.post("/api/jobs", json=body)
    assert answer.status_code == 422
    assert message in answer.json()["detail"]
    assert queue.sent == []


def test_the_script_is_told_every_setting_and_an_mp4_is_published(client, fake, monkeypatch):
    context, _ = fake
    chosen = {
        "codec": "h264", "quality": "best", "bit_depth": 8, "container": "mp4", "audio": "aac",
    }  # fmt: skip
    job = submit(client, output_settings=chosen)
    told = []

    def run(command, **_options):
        told.extend(command)
        out = command[command.index("-o") + 1]
        with open(f"{out}/one.1080p.mp4", "w") as made:
            made.write("x")
        return process.Done(0, "")

    monkeypatch.setattr(process, "run", run)
    upscale.run_next(context)
    given = dict(zip(told[5::2], told[6::2], strict=True))
    assert given == {
        "--height": "1080", "--motion": "auto", "--model": "lanczos", "--codec": "h264",
        "--quality": "best", "--bits": "8", "--container": "mp4", "--audio": "aac",
        "--aspect": "source",
    }  # fmt: skip
    done = client.get(f"/api/jobs/{job['id']}").json()
    assert (done["status"], done["output"]) == ("done", "tv/Show/one.1080p.lanczos.mp4")


def test_a_codec_that_failed_its_trial_is_not_offered(client, context, monkeypatch, tmp_path):
    assert choices(client, "codecs")["av1"]["supported"] is True, "unknown is not refused"
    script = tmp_path / "openupscale.sh"
    script.write_text(
        "#!/bin/sh\nprintf 'hevc 8 hevc_nvenc yes\\nhevc 10 hevc_nvenc no\\n"
        "h264 8 h264_nvenc yes\\nav1 8 av1_nvenc no\\nav1 10 av1_nvenc no\\n"
        "av1-cpu 8 libsvtav1 no\\nav1-cpu 10 libsvtav1 no\\n'\n"
    )
    script.chmod(0o755)
    own = context.settings.model_copy(update={"repo_root": tmp_path})
    heartbeat.beat(context)
    heartbeat.try_encoders(type(context)(own, context.sessions))
    heartbeat.beat(context)
    codecs = choices(client, "codecs")
    assert {name: codec["bit_depths"] for name, codec in codecs.items()} == {
        "hevc": [8], "h264": [8], "av1": [], "av1-cpu": [],
    }  # fmt: skip
    assert {name: codecs[name]["reason"] for name in ("av1", "av1-cpu")} == {
        "av1": "no card here encodes it: that takes an RTX 40 or newer",
        "av1-cpu": "the worker cannot encode it",
    }
    assert client.get("/api/system").json()["gpus"][0]["encodes"] == ["hevc", "h264"]
    for chosen in ({"codec": "av1"}, {"bit_depth": 10}):
        answer = client.post("/api/jobs", json=job_body("Show/one.mkv", output_settings=chosen))
        assert answer.status_code == 400
        assert "the worker cannot encode" in answer.json()["detail"]


def test_one_card_with_av1_is_enough_and_the_other_writes_hevc(client, context):
    rows = [("hevc", 8, "hevc_nvenc"), ("hevc", 10, "hevc_nvenc"), ("av1", 8, "av1_nvenc")]
    for card, has_av1 in ((0, False), (1, True)):
        found = [{"codec": codec, "bits": bits, "encoder": name, "works": codec != "av1" or has_av1}
                 for codec, bits, name in rows]  # fmt: skip
        with context.sessions.begin() as session:
            state.save_worker(session, f"gpu{card}", card, None, utcnow())
            state.save_encoders(session, f"gpu{card}", found)
    av1 = choices(client, "codecs")["av1"]
    assert (av1["supported"], av1["bit_depths"]) == (True, [8])
    assert av1["help"].endswith("Card 0 cannot, and writes HEVC instead.")
    cards = client.get("/api/system").json()["gpus"]
    assert [card["encodes"] for card in cards] == [["hevc"], ["hevc", "av1"]]
    assert submit(client, output_settings={"codec": "av1"})["output_settings"]["codec"] == "av1"


def test_a_job_says_that_its_card_wrote_hevc(client, fake, monkeypatch):
    context, _ = fake
    said = "this card has no AV1 encoder (RTX 40 and newer have one): the file is HEVC"

    def run(command, **_options):
        with open(f"{command[command.index('-o') + 1]}/one.1080p.mkv", "w") as made:
            made.write("x")
        return process.Done(0, f"motion: bob\nnote: {said}\ndone: x\n")

    monkeypatch.setattr(process, "run", run)
    job = submit(client, output_settings={"codec": "av1"})
    upscale.run_next(context)
    done = client.get(f"/api/jobs/{job['id']}").json()
    assert (done["status"], done["note"]) == ("done", said)


def waiting(client) -> list[dict]:
    return client.get("/api/jobs", params={"view": "waiting"}).json()["items"]


def test_a_finished_file_is_left_alone_and_the_answer_says_so(client, context, queue):
    finished = context.settings.output_dir / "tv/Show/one.1080p.lanczos.mkv"
    finished.parent.mkdir(parents=True)
    finished.write_text("precious")
    answer = client.post("/api/jobs", json=job_body("Show")).json()
    assert ([job["source"] for job in waiting(client)], answer["finished"]) == (
        ["tv/Show/two.mkv"],
        1,
    )
    both = client.post("/api/jobs", json=job_body("Show", on_existing="keep_both")).json()
    assert both["finished"] == 0
    with context.sessions() as session:
        targets = {repo.get(session, UUID(job["id"])).target for job in waiting(client)}
    assert targets == {"tv/Show/one.1080p.lanczos (2).mkv", "tv/Show/two.1080p.lanczos.mkv"}


def test_other_settings_for_a_file_that_waits_get_a_name_of_their_own(client):
    submit(client)
    best = {**DEFAULTS, "quality": "best"}
    # The same name, and asked twice for the same: each time there is one job already.
    for on_existing, already in (("skip", 1), ("keep_both", 0), ("keep_both", 1)):
        body = job_body("Show/one.mkv", output_settings=best, on_existing=on_existing)
        assert client.post("/api/jobs", json=body).json()["already"] == already
    assert [job["output_settings"]["quality"] for job in waiting(client)] == ["balanced", "best"]


def test_a_file_that_appeared_meanwhile_is_never_overwritten(client, fake):
    context, _ = fake
    job = submit(client)
    finished = context.settings.output_dir / "tv/Show/one.1080p.lanczos.mkv"
    finished.parent.mkdir(parents=True)
    finished.write_text("precious")
    upscale.run_next(context)
    done = client.get(f"/api/jobs/{job['id']}").json()
    assert (done["status"], done["note"]) == ("done", "skipped: this file was already there")
    assert [file.read_text() for file in published(context)] == ["precious"]


def test_a_failed_job_says_why_in_one_line(client, fake, monkeypatch):
    context, _ = fake
    log = "motion: bob\nerror: HDR video is not supported yet\nfailed: x\nerror: 1 of 1 files failed\n"
    monkeypatch.setattr(process, "run", lambda *_args, **_options: process.Done(1, log))
    job = submit(client)
    upscale.run_next(context)
    failed = client.get(f"/api/jobs/{job['id']}").json()
    assert (failed["status"], failed["note"]) == ("failed", "HDR video is not supported yet")


def test_jobs_from_before_had_todays_defaults(tmp_path):
    from alembic import command
    from alembic.config import Config
    from conftest import ROOT
    from sqlalchemy import create_engine, text

    url = f"sqlite:///{tmp_path}/m.db"
    config = Config(str(ROOT / "backend/alembic.ini"))
    config.set_main_option("sqlalchemy.url", url)
    command.upgrade(config, "0005")
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO jobs (public_id, root, path, engine, height, motion, status, target, log)"
                " VALUES ('a', 'tv', 'a', 'span', 480, 'auto', 'done', 'a', '')"
            )
        )
    command.upgrade(config, "head")
    with engine.connect() as connection:
        stored = connection.execute(text("SELECT output_settings FROM jobs")).scalar()
    engine.dispose()
    assert json.loads(stored) == DEFAULTS
