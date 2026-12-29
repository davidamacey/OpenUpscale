"""Finished files as the browser gets them: one with ranges, a batch as a zip of a known size."""

from __future__ import annotations

import io
import zipfile
from uuid import uuid4

import photo_rows as rows
import pytest
from app.api import downloads
from app.models import Batch


def finished(context, *targets: str, make: bool = True, **fields) -> Batch:
    with context.sessions.begin() as session:
        batch = Batch(label="uploads/Trip")
        session.add(batch)
        session.flush()
        for n, target in enumerate(targets):
            job = rows.job(f"{n}.png", target=target, status="done", batch_id=batch.id)
            for name, value in fields.items():
                setattr(job, name, value)
            session.add(job)
            if make:
                file = context.settings.output_dir / target
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(target.encode() * 1000)
        session.expunge(batch)
    return batch


def job_file(client, **headers):
    (job,) = client.get("/api/jobs").json()["items"]
    return client.get(f"/api/jobs/{job['id']}/file", headers=headers)


def test_a_result_is_saved_under_its_name_and_goes_on_after_a_break(client, context):
    finished(context, 'home/It\'s \u00e4 "photo".png')
    whole = job_file(client)
    assert whole.status_code == 200
    assert whole.headers["content-disposition"].startswith("attachment;")
    assert "%C3%A4" in whole.headers["content-disposition"]
    rest = job_file(client, Range="bytes=100-")
    assert (rest.status_code, rest.content) == (206, whole.content[100:])


@pytest.mark.parametrize("target", ["../secret.png", "link.png", "home/gone.png"])
def test_only_what_is_in_the_output_folder_is_sent(client, context, tmp_path, target):
    (tmp_path / "secret.png").write_bytes(b"secret")
    (context.settings.output_dir / "link.png").symlink_to(tmp_path / "secret.png")
    batch = finished(context, target, make=False)
    assert job_file(client).status_code == 404
    seen = client.get(f"/api/batches/{batch.public_id}/files").json()
    assert seen == {"files": 0, "bytes": 0, "missing": 1}
    assert client.get(f"/api/batches/{batch.public_id}/archive").status_code == 404


def test_a_job_that_is_not_finished_has_no_file(client, context):
    finished(context, "home/a.png", status="running")
    assert job_file(client).status_code == 404
    assert client.get(f"/api/jobs/{uuid4()}/file").status_code == 404


def test_a_batch_is_a_zip_whose_size_is_known(client, context):
    batch = finished(context, "uploads/x/Trip/a.png", "uploads/x/Trip/Day 1/a.png")
    seen = client.get(f"/api/batches/{batch.public_id}/files").json()
    assert (seen["files"], seen["missing"]) == (2, 0)
    answer = client.get(f"/api/batches/{batch.public_id}/archive")
    assert answer.headers["content-disposition"] == "attachment; filename*=utf-8''Trip.zip"
    assert int(answer.headers["content-length"]) == len(answer.content)
    with zipfile.ZipFile(io.BytesIO(answer.content)) as archive:
        assert archive.testzip() is None
        assert sorted(archive.namelist()) == ["Day 1/a.png", "a.png"]
        assert archive.read("a.png") == b"uploads/x/Trip/a.png" * 1000


def test_no_more_than_two_batches_are_sent_at_once_and_each_gives_its_place_back(client, context):
    batch = finished(context, "home/a.png")
    path = f"/api/batches/{batch.public_id}"
    for _ in range(4):
        assert client.get(f"{path}/archive").status_code == 200
        assert client.get(f"/api/batches/{uuid4()}/archive").status_code == 404
    with downloads._ARCHIVES, downloads._ARCHIVES:
        for what in ("archive", "files"):
            answer = client.get(f"{path}/{what}")
            assert answer.status_code == 503
            assert "wait" in answer.json()["detail"]
    assert client.get(f"{path}/files").status_code == 200


def test_a_photo_that_is_judged_blind_is_not_given_away(client, context):
    batch = finished(context, "home/a.png")
    with context.sessions.begin() as session:
        round_ = rows.blind_round(status="ready")
        round_.clips[0].path = "0.png"
        session.add(round_)
    assert job_file(client).status_code == 409
    for what in ("archive", "files"):
        assert client.get(f"/api/batches/{batch.public_id}/{what}").status_code == 409
