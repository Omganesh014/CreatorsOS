"""Unit tests for the direct-YouTube-upload helper (``app.pipeline.youtube``).

The three HTTP operations each accept an injected client, so the request
building, OAuth token refresh, resumable chunking (308 -> 200), and metadata
capping are all exercised offline with a programmable fake client — no network,
no credentials.
"""

from pathlib import Path

import pytest

from app.pipeline.youtube import (
    YouTubeError,
    _snippet,
    initiate_resumable,
    refresh_access_token,
    set_thumbnail,
    upload_chunks,
    upload_to_youtube,
)


class _Resp:
    def __init__(self, status_code=200, json=None, text="", headers=None, content=b""):
        self.status_code = status_code
        self._json = json or {}
        self.text = text
        self.headers = headers or {}
        self.content = content

    def json(self):
        return self._json


class _FakeClient:
    """FIFO queue of responses; records each call as (method, url, kwargs)."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def _next(self, method, url, **kw):
        self.calls.append((method, url, kw))
        return self.responses.pop(0)

    def post(self, url, **kw):
        return self._next("POST", url, **kw)

    def get(self, url, **kw):
        return self._next("GET", url, **kw)

    def put(self, url, **kw):
        return self._next("PUT", url, **kw)

    def close(self):
        pass


# ------------------------------------------------------------------ _snippet
def test_snippet_caps_and_sanitises():
    snip = _snippet(
        "T" * 250,
        "D" * 6000,
        [f"tag{i}" for i in range(80)] + ["", None],
        "27",
        "banana",  # invalid privacy
        made_for_kids=True,
    )
    assert len(snip["snippet"]["title"]) == 100
    assert len(snip["snippet"]["description"]) == 5000
    assert len(snip["snippet"]["tags"]) == 60
    assert all(snip["snippet"]["tags"])  # falsy tags dropped
    assert snip["snippet"]["categoryId"] == "27"
    assert snip["status"]["privacyStatus"] == "private"  # invalid -> private
    assert snip["status"]["selfDeclaredMadeForKids"] is True


def test_snippet_defaults():
    snip = _snippet("", "", [], "", "unlisted", made_for_kids=False)
    assert snip["snippet"]["title"] == "Untitled"
    assert snip["snippet"]["categoryId"] == "22"
    assert snip["status"]["privacyStatus"] == "unlisted"


# --------------------------------------------------------- refresh_access_token
def test_refresh_access_token_returns_token():
    client = _FakeClient([_Resp(200, {"access_token": "ya29.tok"})])
    assert refresh_access_token(client, "id", "sec", "rt") == "ya29.tok"
    assert client.calls[0][2]["data"]["grant_type"] == "refresh_token"


def test_refresh_access_token_errors():
    with pytest.raises(YouTubeError):
        refresh_access_token(_FakeClient([_Resp(400, text="bad")]), "i", "s", "r")
    with pytest.raises(YouTubeError):
        refresh_access_token(_FakeClient([_Resp(200, {})]), "i", "s", "r")


# ---------------------------------------------------------- initiate_resumable
def test_initiate_resumable_returns_location():
    client = _FakeClient([_Resp(200, headers={"Location": "https://session/upload"})])
    loc = initiate_resumable(client, "tok", {"snippet": {}}, 123, "video/mp4")
    assert loc == "https://session/upload"  # capital-L header fallback works
    headers = client.calls[0][2]["headers"]
    assert headers["X-Upload-Content-Length"] == "123"
    assert client.calls[0][2]["params"]["uploadType"] == "resumable"


def test_initiate_resumable_no_location_errors():
    with pytest.raises(YouTubeError):
        initiate_resumable(_FakeClient([_Resp(200, headers={})]), "t", {}, 1, "video/mp4")


# --------------------------------------------------------------- upload_chunks
def test_upload_chunks_resumes_308_then_completes(tmp_path: Path):
    f = tmp_path / "v.mp4"
    f.write_bytes(b"x" * 300_000)
    client = _FakeClient([_Resp(308), _Resp(200, {"id": "vidXYZ"})])
    res = upload_chunks(client, "https://sess", f, 300_000, 262_144)
    assert res == {"id": "vidXYZ"}
    assert len(client.calls) == 2
    assert client.calls[0][2]["headers"]["Content-Range"] == "bytes 0-262143/300000"
    assert client.calls[1][2]["headers"]["Content-Range"] == "bytes 262144-299999/300000"


def test_upload_chunks_floors_chunk_size(tmp_path: Path):
    f = tmp_path / "v.mp4"
    f.write_bytes(b"x" * 300_000)
    client = _FakeClient([_Resp(200, {"id": "one"})])
    upload_chunks(client, "s", f, 300_000, 10)  # 10 -> raised to >=256KiB
    assert len(client.calls) == 1


def test_upload_chunks_hard_error(tmp_path: Path):
    f = tmp_path / "v.mp4"
    f.write_bytes(b"x" * 300_000)
    with pytest.raises(YouTubeError):
        upload_chunks(_FakeClient([_Resp(403, text="denied")]), "s", f, 300_000, 262_144)


# --------------------------------------------------------------- set_thumbnail
def test_set_thumbnail_best_effort(tmp_path: Path):
    img = tmp_path / "t.png"
    img.write_bytes(b"\x89PNG")
    assert set_thumbnail(_FakeClient([_Resp(200)]), "t", "vid", img) is True
    assert set_thumbnail(_FakeClient([_Resp(400, text="x")]), "t", "vid", img) is False


# ------------------------------------------------------------ upload_to_youtube
def test_upload_to_youtube_end_to_end(tmp_path: Path):
    f = tmp_path / "v.mp4"
    f.write_bytes(b"x" * 300_000)
    client = _FakeClient(
        [
            _Resp(200, {"access_token": "tok"}),  # refresh
            _Resp(200, headers={"Location": "https://sess"}),  # initiate
            _Resp(200, {"id": "VID123"}),  # single chunk complete
        ]
    )
    out = upload_to_youtube(
        client_id="i",
        client_secret="s",
        refresh_token="r",
        video_path=f,
        title="Hello",
        description="d",
        tags=["a"],
        client=client,
    )
    assert out["video_id"] == "VID123"
    assert out["url"] == "https://www.youtube.com/watch?v=VID123"
    assert out["studio_url"].endswith("/VID123/edit")
    assert out["privacy_status"] == "private"


def test_upload_to_youtube_guards(tmp_path: Path):
    f = tmp_path / "v.mp4"
    f.write_bytes(b"x" * 10)
    with pytest.raises(YouTubeError):  # missing creds
        upload_to_youtube(
            client_id="",
            client_secret="s",
            refresh_token="r",
            video_path=f,
            title="t",
            description="",
            tags=[],
            client=_FakeClient([]),
        )
    with pytest.raises(YouTubeError):  # missing file
        upload_to_youtube(
            client_id="i",
            client_secret="s",
            refresh_token="r",
            video_path=tmp_path / "missing.mp4",
            title="t",
            description="",
            tags=[],
            client=_FakeClient([]),
        )
