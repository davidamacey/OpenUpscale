"""A sender of the tus protocol, as small as the tests need."""

import base64

TUS = {"Tus-Resumable": "1.0.0"}


def start(client, media: str = "photo", **asked) -> dict:
    body = {"media": media, "files": 1, "bytes": 1} | asked
    answer = client.post("/api/uploads", json=body)
    assert answer.status_code == 200, answer.text
    return answer.json()


def announce(client, set_id: str, name: str, size: int, headers: dict | None = None, **metadata):
    fields = {"filename": name, "filetype": "x", "set": set_id, "modified": "5"} | metadata
    packed = ",".join(
        f"{key} {base64.b64encode(value.encode()).decode()}" for key, value in fields.items()
    )
    sent = {**TUS, "Upload-Length": str(size), "Upload-Metadata": packed, **(headers or {})}
    return client.post("/api/uploads/files", headers=sent)


def send(client, url: str, data: bytes, offset: int = 0, **headers):
    sent = {
        **TUS, "Upload-Offset": str(offset), "Content-Type": "application/offset+octet-stream",
        **headers,
    }  # fmt: skip
    return client.patch(url, content=data, headers=sent)


def upload(client, set_id: str, name: str, data: bytes) -> str:
    """All of a file; gives its address."""
    made = announce(client, set_id, name, len(data))
    assert made.status_code == 201, made.text
    url = made.headers["location"]
    assert send(client, url, data).status_code == 204
    return url


def files(client, set_id: str) -> list[dict]:
    return client.get(f"/api/uploads/{set_id}/files").json()["items"]
