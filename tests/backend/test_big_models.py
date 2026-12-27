"""SeedVR2: a model of two files that fits only a large card, and never keeps the other cards from working."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from app.models import Output, Preview, PreviewOutput
from app.services import cards, engines, model_files, weights
from app.worker import model_files as downloader
from app.worker import recover, tasks, upscale
from app.worker.model_files import utcnow
from conftest import gpu, install, job_body, on_card, outputs_of, queue_videos
from sqlalchemy import select
from test_worker_render import stored_round

SMALL_MB = 12288
MODEL, OTHER, VAE = "seedvr2-3b", "seedvr2-7b", "seedvr2-vae"


def shown(client, engine: str = MODEL) -> dict:
    return next(e for e in client.get("/api/engines").json() if e["id"] == engine)


def job_states(client) -> dict[str, str]:
    return {j["engine"]: j["status"] for j in client.get("/api/jobs").json()["items"]}


@pytest.fixture
def installed(context) -> None:
    install(context.settings, context.sessions, MODEL, VAE)


@pytest.fixture
def small(context, monkeypatch):
    """The worker of a card of 12 GB, beside the large card 0."""
    other = on_card(context, 1, SMALL_MB)
    monkeypatch.setattr(tasks, "context", lambda: other)
    monkeypatch.setattr(
        "app.worker.heartbeat.QUERY",
        ["echo", ", ".join(map(str, gpu(total_mb=SMALL_MB).values()))],
    )
    return other


@pytest.fixture
def sent(queue, monkeypatch) -> list[tuple]:
    monkeypatch.setattr(tasks, "CeleryDispatcher", lambda _app: queue)
    return queue.sent


def test_a_model_is_ready_when_all_its_files_are(client, context):
    install(context.settings, context.sessions, MODEL)
    card = shown(client)
    assert (card["state"], card["installed"]) == ("missing", False)
    files = weights.manifest(context.settings)
    assert card["size_bytes"] == files[MODEL].size_bytes + files[VAE].size_bytes
    install(context.settings, context.sessions, VAE)
    card = shown(client)
    assert (card["state"], card["installed"]) == ("ready", True)
    assert shown(client, OTHER)["installed"] is False


def test_a_download_asks_for_the_files_that_are_missing(client, context):
    install(context.settings, context.sessions, VAE)
    assert client.post(f"/api/engines/{MODEL}/download").json()["state"] == "waiting"
    with context.sessions() as session:
        rows = {n: r.status for n, r in model_files.repo.listing(session).items() if n != "span"}
    assert rows == {MODEL: "queued", VAE: "ready"}


def test_files_that_were_there_before_are_checked(client, context, queue):
    for name in (MODEL, VAE):
        item = weights.manifest(context.settings)[name]
        (context.settings.model_store_dir / item.file).write_bytes(b"not a model")
    recover.downloader(context, queue, utcnow())
    downloader.run_waiting(context)
    assert shown(client)["state"] == "damaged"


def test_the_file_two_models_share_stays_with_the_other(client, context, installed):
    install(context.settings, context.sessions, OTHER)
    with context.sessions.begin() as session:
        for row in model_files.repo.listing(session).values():
            row.managed = True
    assert client.delete(f"/api/engines/{MODEL}/weights").status_code == 200
    downloader.run_waiting(context)
    assert (shown(client)["state"], shown(client, OTHER)["state"]) == ("missing", "ready")
    assert client.delete(f"/api/engines/{OTHER}/weights").status_code == 200
    downloader.run_waiting(context)
    left = {path.name for path in context.settings.model_store_dir.iterdir()}
    assert left == {"2xLiveActionV1_SPAN_490000.pth"}


def test_it_is_said_to_be_very_slow_and_is_in_no_default(client, context):
    for name, needs in ((MODEL, 22), (OTHER, 26)):
        card = shown(client, name)
        assert (card["cost"], card["needs_gb"]) == ("extreme", needs)
        assert "slow" in card["weak_at"]
    client.post("/api/engines/download")
    assert shown(client)["state"] == "missing"
    assert not {p["uses"] for p in client.get("/api/presets").json()} & {MODEL, OTHER}


def test_a_small_card_leaves_the_job_to_a_large_one(client, fake, installed, small):
    context, _ = fake
    queue_videos(client, engine=MODEL)
    queue_videos(client, "Show/two.mkv", engine="lanczos")
    little = small.__class__(
        context.settings.model_copy(update={"worker_gpu": 1}), context.sessions
    )
    assert upscale.run_next(little)
    assert not upscale.run_next(little)
    assert job_states(client) == {MODEL: "queued", "lanczos": "done"}
    assert upscale.run_next(context)
    assert job_states(client)[MODEL] == "done"


def test_a_job_that_no_card_can_do_is_refused(client, context, installed, small):
    pinned = client.post("/api/jobs", json=job_body("Show/one.mkv", engine=MODEL, card=1))
    assert (pinned.status_code, "22 GB" in pinned.json()["detail"]) == (400, True)
    on_card(context, 0, SMALL_MB)
    nowhere = client.post("/api/jobs", json=job_body("Show/one.mkv", engine=MODEL))
    assert (nowhere.status_code, "22 GB" in nowhere.json()["detail"]) == (400, True)
    round_ = client.post(
        "/api/rounds",
        json={
            "name": "r", "source_kind": "film", "engines": ["lanczos", MODEL],
            "clips": [{"root": "tv", "path": "Show/one.mkv", "start_s": 0, "seconds": 2}],
        },
    )  # fmt: skip
    assert (round_.status_code, "22 GB" in round_.json()["detail"]) == (400, True)


def test_a_waiting_job_says_that_it_needs_memory(client, context, installed):
    (job,) = queue_videos(client, engine=MODEL)
    assert client.get(f"/api/jobs/{job['id']}").json()["waits_for"] is None
    with context.sessions.begin() as session:
        cards.record(session, 0, gpu(used_mb=40000), busy=False)
    assert "22 GB" in client.get(f"/api/jobs/{job['id']}").json()["waits_for"]
    # Then it is its own work that fills the card, and that ends.
    with context.sessions.begin() as session:
        cards.record(session, 0, gpu(used_mb=40000), busy=True)
    assert client.get(f"/api/jobs/{job['id']}").json()["waits_for"] is None


def test_a_version_of_a_round_goes_on_to_the_card_that_can_make_it(context, installed, small, sent):
    (output,) = outputs_of(context, stored_round(context, "progressive", [MODEL]))
    tasks.render_output(str(output))
    assert ("render_output", output, "gpu0") in sent
    with context.sessions() as session:
        assert session.scalar(select(Output.status)) == "queued"


def test_a_preview_goes_on_to_the_card_that_can_make_it(context, installed, small, sent):
    with context.sessions.begin() as session:
        fields = {"height": 480, "motion": "progressive"}
        session.add(
            Preview(
                root="tv", path="Show/one.mkv", start_s=0, seconds=2, duration_s=4, frame_rate=0,
                motion=fields["motion"], status="queued",
                outputs=[PreviewOutput(position=0, label="a", preset="a", engine=MODEL, height=480,
                                       aspect="source", output_settings={}, status="queued")],
            )
        )  # fmt: skip
    tasks.make_previews()
    assert ("previews", "gpu0") in sent
    with context.sessions() as session:
        assert session.scalar(select(Preview.status)) == "queued"


def test_what_only_a_large_card_can_do_does_not_hold_up_the_small_one(
    client, fake, installed, small
):
    context, _ = fake
    stored_round(context, "progressive", [MODEL])
    queue_videos(client, engine="lanczos")
    little = small.__class__(
        context.settings.model_copy(update={"worker_gpu": 1}), context.sessions
    )
    assert not upscale.run_next(context)
    assert upscale.run_next(little)


def test_the_catalogue_names_files_of_the_manifest(settings):
    files = weights.manifest(settings)
    for engine in engines.catalogue().values():
        assert set(engine.weights) <= set(files)
        assert engine.needs_gb in (0, 22, 26)


def test_messages_name_the_queue_of_a_card():
    from app.services.dispatch import CeleryDispatcher

    calls = []
    app = SimpleNamespace(send_task=lambda name, **options: calls.append((name, options["queue"])))
    CeleryDispatcher(app).previews(card=2)
    CeleryDispatcher(app).render_output("x")
    assert calls == [("openupscale.previews", "gpu2"), ("openupscale.render_output", "gpu")]
