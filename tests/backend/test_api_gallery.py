"""Titles and pictures: Plex first, then a file beside the video, then a still.

Plex is a small local server that answers like one, so python-plexapi itself runs.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import threading
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from app.config import Settings
from app.main import create_app
from app.services.plex import PlexLibrary
from app.services.plex_index import Art, SuffixIndex, split
from fastapi.testclient import TestClient

TOKEN = "s3cret-plex-token"


def jpeg(path: Path, size: str) -> bytes:
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=size={size}",
         "-frames:v", "1", "-update", "1", str(path)],
        check=True,
        timeout=60,
    )  # fmt: skip
    return path.read_bytes()


def size_of(data: bytes, path: Path) -> str:
    path.write_bytes(data)
    done = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=width,height", "-of", "csv=p=0",
         str(path)],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )  # fmt: skip
    return done.stdout.strip()


def _video(key: int, title: str, file: str, extra: str = "") -> str:
    return (
        f'<Video ratingKey="{key}" key="/library/metadata/{key}" title="{title}" '
        f'thumb="/library/metadata/{key}/thumb/1" summary="About {title}." {extra}>'
        f'<Media id="{key}"><Part id="{key}" file="{file}"/></Media></Video>'
    )


ANSWERS = {
    ("/", None): '<MediaContainer friendlyName="fake" version="1.40.0" machineIdentifier="m"/>',
    ("/library", None): '<MediaContainer identifier="com.plexapp.plugins.library"/>',
    ("/library/sections", None): (
        '<MediaContainer><Directory key="1" type="show" title="TV" uuid="a"/>'
        '<Directory key="2" type="movie" title="Films" uuid="b"/></MediaContainer>'
    ),
    ("/library/sections/1/all", "2"): (
        '<MediaContainer size="1" totalSize="1"><Directory type="show" ratingKey="10" '
        'key="/library/metadata/10/children" title="The Show" year="1993" summary="A show." '
        'thumb="/library/metadata/10/thumb/1"/></MediaContainer>'
    ),
    ("/library/sections/1/all", "4"): (
        '<MediaContainer size="1" totalSize="1">'
        + _video(
            11,
            "Pilot",
            "/data/tv/Show/one.mkv",
            'type="episode" grandparentRatingKey="10" parentIndex="7" index="3"',
        )
        + "</MediaContainer>"
    ),
    ("/library/sections/2/all", "1"): (
        '<MediaContainer size="1" totalSize="1">'
        + _video(
            20, "Big Film", "D:\\media\\movies\\Big Film\\film.mkv", 'type="movie" year="2001"'
        )
        + "</MediaContainer>"
    ),
}


class FakePlex(ThreadingHTTPServer):
    def __init__(self, picture: bytes) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.picture = picture
        self.requests: list[tuple[str, str | None]] = []
        self.picture_status = 200

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}"


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        parts = urlsplit(self.path)
        self.server.requests.append((self.path, self.headers.get("X-Plex-Token")))
        kind = parse_qs(parts.query).get("type", [None])[0]
        if self.headers.get("X-Plex-Token") != TOKEN:
            self._send(401, "text/html", b"no")
        elif parts.path == "/photo/:/transcode":
            self._send(self.server.picture_status, "image/jpeg", self.server.picture)
        elif (parts.path, kind) in ANSWERS:
            self._send(200, "text/xml", ANSWERS[parts.path, kind].encode())
        else:
            self._send(404, "text/html", b"unknown")

    def _send(self, status: int, kind: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:
        pass


@pytest.fixture
def plex_server(tmp_path):
    server = FakePlex(jpeg(tmp_path / "plex.jpg", "64x96"))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def films(settings, sample) -> Settings:
    (settings.media_dir / "movies/Big Film").mkdir()
    shutil.copy(sample, settings.media_dir / "movies/Big Film/film.mkv")
    return settings


def client_with(context, queue, url: str, token: str = TOKEN) -> TestClient:
    app = create_app(context.settings, context.sessions, queue)
    app.state.plex = PlexLibrary(url, token)
    app.state.plex.refresh()
    app.state.plex.wait(30)
    return TestClient(app)


@pytest.fixture
def with_plex(films, context, queue, plex_server) -> TestClient:
    return client_with(context, queue, plex_server.url)


def entries(client: TestClient, root: str, path: str = "") -> dict[str, dict]:
    answer = client.get("/api/media/browse", params={"root": root, "path": path})
    assert answer.status_code == 200, answer.text
    return {item["name"]: item for item in answer.json()["items"]}


def thumb(client: TestClient, root: str, path: str):
    return client.get("/api/media/thumb", params={"root": root, "path": path})


def cached(settings: Settings) -> list[str]:
    return sorted(p.name for p in (settings.work_dir / "thumbs").glob("*"))


def test_plex_names_shows_episodes_and_movies(with_plex, tmp_path):
    show = entries(with_plex, "tv")["Show"]
    assert (show["title"], show["subtitle"], show["summary"], show["poster"]) == (
        "The Show",
        "1993",
        "A show.",
        True,
    )
    episodes = entries(with_plex, "tv", "Show")
    one, two = episodes["one.mkv"], episodes["two.mkv"]
    assert (one["title"], one["subtitle"], one["poster"]) == ("Pilot", "S7 E3", False)
    assert (two["title"], two["subtitle"]) == (None, None)
    film = entries(with_plex, "movies", "Big Film")["film.mkv"]
    assert (film["title"], film["subtitle"], film["poster"]) == ("Big Film", "2001", True)
    assert entries(with_plex, "movies")["Big Film"]["title"] == "Big Film"


def test_a_season_folder_is_named_by_its_season(context, queue, films, plex_server, monkeypatch):
    season = _video(
        12,
        "Later",
        "/data/tv/Show/Show Season 2/later.mkv",
        'type="episode" grandparentRatingKey="10" parentIndex="2" index="1" '
        'parentThumb="/library/metadata/12/thumb/1"',
    )
    key = ("/library/sections/1/all", "4")
    monkeypatch.setitem(
        ANSWERS, key, f'<MediaContainer size="1" totalSize="1">{season}</MediaContainer>'
    )
    (films.media_dir / "tv/Show/Show Season 2").mkdir()
    client = client_with(context, queue, plex_server.url)
    folder = entries(client, "tv", "Show")["Show Season 2"]
    assert (folder["title"], folder["subtitle"]) == ("Season 2", "The Show")
    assert entries(client, "tv")["Show"]["title"] == "The Show"


def test_the_index_never_asks_for_items_one_by_one(with_plex, plex_server):
    entries(with_plex, "tv", "Show")
    paths = [urlsplit(path).path for path, _ in plex_server.requests]
    assert paths.count("/library/sections/1/all") == 2
    assert not [path for path in paths if path.startswith("/library/metadata/")]


def test_plex_wins_over_a_file_beside_and_is_cached(with_plex, plex_server, films, tmp_path):
    jpeg(films.media_dir / "tv/Show/one.jpg", "40x30")
    first = thumb(with_plex, "tv", "Show/one.mkv")
    assert first.status_code == 200
    assert first.content == plex_server.picture
    assert first.headers["content-type"] == "image/jpeg"
    assert first.headers["cache-control"] == "private, max-age=86400"
    asked = len(plex_server.requests)
    assert thumb(with_plex, "tv", "Show/one.mkv").content == plex_server.picture
    assert len(plex_server.requests) == asked


def test_the_token_stays_on_the_server(with_plex, plex_server, caplog):
    caplog.set_level(logging.DEBUG)
    answers = [
        with_plex.get("/api/system"),
        with_plex.get("/api/media/browse", params={"root": "tv"}),
        thumb(with_plex, "tv", "Show"),
        thumb(with_plex, "tv", "Show/one.mkv"),
        with_plex.get("/api/openapi.json"),
    ]
    plex_server.picture_status = 500
    answers.append(thumb(with_plex, "movies", "Big Film"))
    for answer in answers:
        assert TOKEN not in answer.text + str(dict(answer.headers))
    # Sent in the header, never in an address, and no address with it reaches a log.
    assert plex_server.requests
    assert all(TOKEN not in path and token == TOKEN for path, token in plex_server.requests)
    assert TOKEN not in caplog.text
    assert TOKEN not in repr(replace(with_plex.app.state.settings, plex_token=TOKEN))


def test_a_refused_picture_falls_through_and_is_asked_again_soon(with_plex, plex_server):
    plex_server.picture_status = 500
    answer = thumb(with_plex, "tv", "Show/one.mkv")
    assert answer.status_code == 200
    assert answer.content != plex_server.picture
    assert answer.headers["cache-control"] == "private, max-age=60"


@pytest.mark.parametrize(
    ("url", "token", "status"),
    [("", "", "off"), ("http://127.0.0.1:9", TOKEN, "error"), ("SERVER", "wrong", "error")],
)
def test_without_plex_browsing_goes_on(films, context, queue, plex_server, url, token, status):
    url = plex_server.url if url == "SERVER" else url
    client = client_with(context, queue, url, token)
    assert client.get("/api/system").json()["plex"] == status
    one = entries(client, "tv", "Show")["one.mkv"]
    assert one["title"] is None
    assert thumb(client, "tv", "Show/one.mkv").status_code == 200


def test_the_system_report_says_connected(with_plex):
    assert with_plex.get("/api/system").json()["plex"] == "connected"


def test_a_still_keeps_the_display_shape_and_is_made_once(client, settings, sample, tmp_path):
    anamorphic = settings.media_dir / "home/wide.mkv"
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(sample), "-vf", "setsar=32/27",
         "-c:v", "mpeg4", "-an", str(anamorphic)],
        check=True,
        timeout=60,
    )  # fmt: skip
    answer = thumb(client, "home", "wide.mkv")
    assert answer.status_code == 200
    # 160x120 with pixel shape 32:27 is shown 128:81 wide.
    assert size_of(answer.content, tmp_path / "got.jpg") == "480,302"
    stored = cached(settings)
    assert len(stored) == 1
    first = (settings.work_dir / "thumbs" / stored[0]).stat().st_mtime_ns
    assert thumb(client, "home", "wide.mkv").content == answer.content
    assert (settings.work_dir / "thumbs" / stored[0]).stat().st_mtime_ns == first


def test_artwork_beside_a_video_or_in_a_folder(client, settings, tmp_path):
    show = settings.media_dir / "tv/Show"
    assert thumb(client, "tv", "Show").status_code == 404
    poster = jpeg(show / "Folder.JPG", "20x30")
    assert thumb(client, "tv", "Show").content == poster
    still = jpeg(show / "one-thumb.jpg", "32x18")
    assert thumb(client, "tv", "Show/one.mkv").content == still
    exact = jpeg(show / "ONE.jpg", "16x10")
    assert thumb(client, "tv", "Show/one.mkv").content == exact
    assert cached(settings) == []


def test_pictures_cannot_reach_outside_the_root(client, settings, sample, tmp_path):
    outside = settings.media_dir.parent / "private"
    outside.mkdir()
    jpeg(outside / "secret.jpg", "20x30")
    shutil.copy(sample, outside / "secret.mkv")
    show = settings.media_dir / "tv/Show"
    (show / "poster.jpg").symlink_to(outside / "secret.jpg")
    (show / "linkdir").symlink_to(outside)
    assert thumb(client, "tv", "Show").status_code == 404
    for path in ("../../private/secret.mkv", "Show/linkdir", "Show/linkdir/secret.mkv"):
        assert thumb(client, "tv", path).status_code == 400, path
    assert thumb(client, "tv", str(outside / "secret.mkv")).status_code == 400


def test_a_file_that_gives_no_still_is_tried_once(client, settings):
    (settings.media_dir / "home/broken.mkv").write_bytes(b"not a video")
    assert thumb(client, "home", "broken.mkv").status_code == 404
    assert [name.rsplit(".", 1)[1] for name in cached(settings)] == ["none"]
    assert thumb(client, "home", "broken.mkv").status_code == 404
    (settings.media_dir / "home/notes.txt").write_text("x")
    assert thumb(client, "home", "notes.txt").status_code == 400


def art(title: str) -> Art:
    return Art(title, None, None, f"/{title}", poster=True)


def test_the_longest_ending_wins_and_a_tie_matches_nothing():
    index = SuffixIndex()
    index.add(split("/data/tv/A/Season 1/e1.mkv"), art("a"))
    index.add(split("/data/kids/B/Season 1/e1.mkv"), art("b"))
    index.add(split("/data/films/solo.mkv"), art("solo"))
    assert index.match(split("A/Season 1/e1.mkv")).title == "a"
    assert index.match(split("kids/B/Season 1/e1.mkv")).title == "b"
    assert index.match(split("Season 1/e1.mkv")) is None
    assert index.match(split("C/e1.mkv")) is None
    assert index.match(split("solo.mkv")).title == "solo"
    assert index.match(()) is None
