"""Search over the indexed library, the rounds and the queue."""

from __future__ import annotations

import shutil
import threading
from datetime import timedelta
from uuid import UUID

import pytest
from app.models import MediaFile, utcnow
from app.repositories import library as repo
from app.repositories import rounds as rounds_repo
from app.repositories import state
from app.services import library as service
from app.services.plex_index import Art, SuffixIndex, split
from app.worker import library, recover, upscale
from conftest import make_video
from sqlalchemy import select


def add(settings, sample, *paths: str) -> None:
    for path in paths:
        target = settings.media_dir / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(sample, target)


def index(client, context) -> dict:
    client.post("/api/media/index").raise_for_status()
    library.index(context)
    return client.get("/api/media/index").json()


def found(client, **params) -> list[str]:
    answer = client.get("/api/media/search", params=params)
    assert answer.status_code == 200, answer.text
    return [f"{hit['root']}/{hit['path']}" for hit in answer.json()["items"]]


@pytest.fixture
def shows(client, context, settings, sample):
    add(
        settings,
        sample,
        "tv/Sample Programme/Season 7/Sample Programme - S07E03 - First Story.avi",
        "tv/Sample Programme/Season 7/Sample Programme - S07E10 - Second Story.avi",
        "tv/Sample Programme/Season 10/Sample Programme - S10E01.avi",
        "tv/STAR/STAR - Season 07/7x12 - Third Story.mkv",
        "movies/Big Film (2001)/Big Film (2001).mkv",
        "home/birthday 100%.mp4",
    )
    assert index(client, context)["status"] == "done"
    return client


@pytest.mark.parametrize(
    ("q", "expected"),
    [
        ("first story", ["S07E03"]),
        ("Sample Programme s07e03", ["S07E03"]),
        ("improvement 7x03", ["S07E03"]),
        ("improvement s7", ["S07E03", "S07E10"]),
        ("comrade", ["7x12"]),
        ("star s07e12", ["7x12"]),
        ("big film 2001", ["Big Film (2001).mkv"]),
        ("100%", ["birthday 100%"]),
        ("1__%", []),
        ("birth%100%", []),
        ("nothing like it", []),
    ],
)
def test_words_are_found_in_titles_shows_and_episode_codes(shows, q, expected):
    paths = found(shows, q=q)
    assert len(paths) == len(expected)
    assert all(part in path for part, path in zip(expected, paths, strict=True))


def test_what_a_file_name_says_is_shown(shows):
    (hit,) = shows.get("/api/media/search", params={"q": "first story"}).json()["items"]
    assert (hit["show"], hit["title"], hit["subtitle"]) == (
        "Sample Programme",
        "First Story",
        "S7 E3",
    )
    assert (hit["height"], hit["upscaled"]) == (120, False)
    assert shows.get(hit["thumb_url"]).headers["content-type"] == "image/jpeg"


def test_filters_narrow_the_list(shows, client, context, settings):
    assert found(shows, root="movies") == ["movies/Big Film (2001)/Big Film (2001).mkv"]
    assert found(shows, root="home") == ["home/birthday 100%.mp4"]
    assert found(shows, resolution="hd") == []
    with context.sessions.begin() as session:
        row = session.scalars(select(MediaFile).where(MediaFile.root == "movies")).one()
        row.height = 1080
    assert found(shows, resolution="hd") == ["movies/Big Film (2001)/Big Film (2001).mkv"]
    assert len(found(shows, resolution="sd")) == 7
    assert client.get("/api/media/search", params={"resolution": "tiny"}).status_code == 422


def test_pages_follow_the_order_of_the_episodes(shows):
    seen, cursor = [], None
    while True:
        params = {"limit": 2, "root": "tv", **({"cursor": cursor} if cursor else {})}
        page = shows.get("/api/media/search", params=params).json()
        seen += [hit["path"] for hit in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert len(seen) == len(set(seen)) == 6
    improvement = [p.rsplit("/", 1)[1][19:25] for p in seen if p.startswith("Home")]
    assert improvement == ["S07E03", "S07E10", "S10E01"]
    stranger = "00000000-0000-4000-8000-000000000000"
    assert shows.get("/api/media/search", params={"cursor": stranger}).status_code == 400


def test_an_upscale_is_known_from_the_output_folder_and_from_the_queue(shows, fake, client):
    context, _ = fake
    made = context.settings.output_dir / "movies/Big Film (2001)/Big Film (2001).1080p.span.mkv"
    made.parent.mkdir(parents=True)
    made.write_bytes(b"x")
    index(client, context)
    assert found(client, upscaled=True) == ["movies/Big Film (2001)/Big Film (2001).mkv"]

    body = {"root": "tv", "path": "Show/one.mkv", "engine": "lanczos"}
    job = client.post("/api/jobs", json=body).json()["jobs"][0]
    upscale.run_job(context, UUID(job["id"]))
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "done"
    assert "tv/Show/one.mkv" in found(client, upscaled=True)
    assert "tv/Show/one.mkv" not in found(client, upscaled=False)

    made.unlink()
    index(client, context)
    assert found(client, q="big film", upscaled=False) == [
        "movies/Big Film (2001)/Big Film (2001).mkv"
    ]


@pytest.mark.parametrize(
    "name", ["one.1080p.span.mkv", "one.1080p.span.mp4", "one.1080p.span.bob (2).mkv", "one.mkv.480p.vsr.mp4"]
)  # fmt: skip
def test_every_name_a_job_gives_counts_as_an_upscale(client, context, name):
    made = context.settings.output_dir / "tv/Show" / name
    made.parent.mkdir(parents=True)
    made.write_bytes(b"x")
    index(client, context)
    assert found(client, upscaled=True) == ["tv/Show/one.mkv"]


def test_a_second_run_reads_only_what_changed(client, context, settings, sample, monkeypatch):
    index(client, context)
    read = []
    real = library.probe.media_info
    monkeypatch.setattr(
        library.probe, "media_info", lambda path: (read.append(path.name), real(path))[1]
    )
    index(client, context)
    assert read == []
    make_video(settings.media_dir / "tv/Show/two.mkv", seconds=2)
    add(settings, sample, "tv/Show/three.mkv")
    (settings.media_dir / "tv/Show/one.mkv").unlink()
    index(client, context)
    assert sorted(read) == ["three.mkv", "two.mkv"]
    assert found(client) == ["tv/Show/three.mkv", "tv/Show/two.mkv"]


def test_a_folder_that_is_away_keeps_its_videos_in_the_index(client, context, settings):
    index(client, context)
    (settings.media_dir / "tv").rename(settings.media_dir / "away")
    (settings.media_dir / "tv").mkdir()
    assert index(client, context)["status"] == "done"
    assert len(found(client)) == 2


def test_a_damaged_file_is_listed_without_a_size(client, context, settings):
    (settings.media_dir / "home/broken.avi").write_bytes(b"not a video")
    assert index(client, context)["status"] == "done"
    (hit,) = client.get("/api/media/search", params={"root": "home"}).json()["items"]
    assert hit["height"] is None


def test_plex_titles_can_be_searched_and_stay(client, context):
    class Named:
        files = SuffixIndex()

        def file(self, path):
            return self.files.match(split(path))

    index(client, context)
    pilot = Art("Pilot", "S7 E3", None, None, False, show="S*T*A*R", season=7, episode=3)
    Named.files.add(split("/data/tv/Show/one.mkv"), pilot)
    service.name_from_plex(context.sessions, Named())
    index(client, context)
    assert found(client, q="s*t*a*r pilot s07e03") == ["tv/Show/one.mkv"]
    (hit,) = client.get("/api/media/search", params={"q": "pilot"}).json()["items"]
    assert (hit["show"], hit["title"], hit["subtitle"]) == ("S*T*A*R", "Pilot", "S7 E3")


def test_the_index_is_made_at_start_and_then_every_hour(context, queue):
    now = utcnow()
    recover.downloader(context, queue, now)
    assert queue.sent == [("index_library",)]
    library.index(context)
    queue.sent.clear()
    recover.downloader(context, queue, now)
    assert queue.sent == []
    with context.sessions.begin() as session:
        state.update_task(session, "index", heartbeat_at=now - timedelta(hours=2))
    recover.downloader(context, queue, now)
    assert queue.sent == [("index_library",)]


def test_two_runs_at_once_index_every_file_once(client, context):
    for _ in range(2):
        threads = [
            threading.Thread(target=library.scan, args=(context, lambda _count: None))
            for _ in range(2)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(60)
    with context.sessions() as session:
        assert len(repo.known(session, "tv", "", 100)) == 2


def round_named(client, name: str, path: str = "Show/one.mkv", kind: str = "film") -> str:
    clips = [{"root": "tv", "path": path, "start_s": 0, "seconds": 2}]
    body = {"name": name, "source_kind": kind, "clips": clips, "engines": ["lanczos", "span"]}
    return client.post("/api/rounds", json=body).json()["id"]


def test_rounds_are_found_by_name_and_by_their_videos(client, context):
    first = round_named(client, "Winter 100%", "Show/one.mkv")
    second = round_named(client, "Summer", "Show/two.mkv", "animation")
    with context.sessions.begin() as session:
        rounds_repo.get(session, UUID(second)).status = "ready"

    def ids(**params) -> list[str]:
        return [r["id"] for r in client.get("/api/rounds", params=params).json()["items"]]

    assert ids() == [second, first]
    assert ids(q="winter") == [first]
    assert ids(q="two.mkv") == [second]
    assert ids(q="summer two") == [second]
    assert ids(q="0%") == [first]
    assert ids(status="ready") == [second]
    assert ids(source_kind="film") == [first]
    # Before the scores nothing tells which engines are in a round.
    assert ids(q="lanczos") == ids(q="span") == []


def test_jobs_are_found_by_their_video_and_status(client):
    for name in ("one", "two"):
        body = {"root": "tv", "path": f"Show/{name}.mkv", "engine": "lanczos"}
        client.post("/api/jobs", json=body).raise_for_status()

    def sources(**params) -> list[str]:
        return [j["source"] for j in client.get("/api/jobs", params=params).json()["items"]]

    assert sources(q="show TWO") == ["tv/Show/two.mkv"]
    assert len(sources(status="queued")) == 2
    assert sources(status="done") == []
    page = client.get("/api/jobs", params={"q": "show", "limit": 1}).json()
    after = client.get("/api/jobs", params={"q": "show", "cursor": page["next_cursor"]}).json()
    assert [j["source"] for j in after["items"]] == ["tv/Show/one.mkv"]
