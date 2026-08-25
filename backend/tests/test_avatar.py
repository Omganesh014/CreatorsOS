"""Unit tests for the talking-head avatar renderer (``app.pipeline.avatar``).

Both providers (D-ID, HeyGen) are driven offline with a programmable fake
client: auth encoding, asset upload, job creation, polling, download, and the
graceful-failure guardrails all run without network or API keys.
"""

import base64
from pathlib import Path

import pytest

from app.pipeline import avatar as av


class _Resp:
    def __init__(self, status_code=200, json=None, text="", content=b""):
        self.status_code = status_code
        self._json = json or {}
        self.text = text
        self.content = content

    def json(self):
        return self._json


class _FakeClient:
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

    def close(self):
        pass


class _Settings:
    """Minimal settings shim covering the avatar-related fields."""

    def __init__(self, **kw):
        self.avatar_provider = "d-id"
        self.d_id_api_key = ""
        self.heygen_api_key = ""
        self.avatar_image_path = ""
        self.avatar_image_url = ""
        self.heygen_avatar_id = ""
        self.heygen_voice_id = ""
        self.avatar_poll_timeout_s = 30
        self.__dict__.update(kw)


TOKEN = base64.b64encode(b"user:pass").decode()


# ------------------------------------------------------------------ auth
def test_d_id_auth_encodes_raw_credentials():
    assert av._d_id_auth("me@x.com:pw") == "Basic " + base64.b64encode(b"me@x.com:pw").decode()


def test_d_id_auth_passes_through_token():
    assert av._d_id_auth(TOKEN) == f"Basic {TOKEN}"


# ------------------------------------------------------------------ D-ID
def test_d_id_render_uploads_image_and_audio(tmp_path: Path):
    audio = tmp_path / "n.mp3"
    audio.write_bytes(b"AUDIO")
    face = tmp_path / "face.png"
    face.write_bytes(b"\x89PNGFACE")
    out = tmp_path / "avatar.mp4"
    client = _FakeClient(
        [
            _Resp(201, {"url": "https://d-id/img"}),  # image upload
            _Resp(201, {"url": "https://d-id/aud"}),  # audio upload
            _Resp(201, {"id": "talk1"}),  # create talk
            _Resp(200, {"status": "done", "result_url": "https://d-id/vid"}),  # poll
            _Resp(200, content=b"MP4BYTES"),  # download
        ]
    )
    av._d_id_render(
        client,
        api_key="me@x.com:pw",
        audio_path=audio,
        image_path=str(face),
        image_url="",
        out_path=out,
        poll_timeout_s=30,
    )
    assert out.read_bytes() == b"MP4BYTES"
    create_body = client.calls[2][2]["json"]
    assert create_body["script"]["type"] == "audio"
    assert create_body["script"]["audio_url"] == "https://d-id/aud"
    assert create_body["source_url"] == "https://d-id/img"


def test_d_id_render_public_url_skips_image_upload(tmp_path: Path):
    audio = tmp_path / "n.mp3"
    audio.write_bytes(b"AUDIO")
    out = tmp_path / "avatar.mp4"
    client = _FakeClient(
        [
            _Resp(201, {"url": "https://d-id/aud2"}),  # audio upload only
            _Resp(201, {"id": "talk2"}),
            _Resp(200, {"status": "done", "result_url": "https://d-id/vid2"}),
            _Resp(200, content=b"VID2"),
        ]
    )
    av._d_id_render(
        client,
        api_key=TOKEN,
        audio_path=audio,
        image_path="",
        image_url="https://public/face.jpg",
        out_path=out,
        poll_timeout_s=30,
    )
    assert len(client.calls) == 4  # no image upload
    assert client.calls[1][2]["json"]["source_url"] == "https://public/face.jpg"


def test_d_id_render_error_status(tmp_path: Path):
    audio = tmp_path / "n.mp3"
    audio.write_bytes(b"AUDIO")
    client = _FakeClient(
        [
            _Resp(201, {"url": "u"}),
            _Resp(201, {"id": "t"}),
            _Resp(200, {"status": "error", "error": "bad face"}),
        ]
    )
    with pytest.raises(av.AvatarError):
        av._d_id_render(
            client,
            api_key=TOKEN,
            audio_path=audio,
            image_path="",
            image_url="https://f.jpg",
            out_path=tmp_path / "x.mp4",
            poll_timeout_s=30,
        )


def test_d_id_render_requires_face(tmp_path: Path):
    audio = tmp_path / "n.mp3"
    audio.write_bytes(b"AUDIO")
    with pytest.raises(av.AvatarError):
        av._d_id_render(
            _FakeClient([]),
            api_key=TOKEN,
            audio_path=audio,
            image_path="",
            image_url="",
            out_path=tmp_path / "x.mp4",
            poll_timeout_s=30,
        )


# ------------------------------------------------------------------ HeyGen
def test_heygen_render_end_to_end(tmp_path: Path):
    out = tmp_path / "h.mp4"
    client = _FakeClient(
        [
            _Resp(200, {"data": {"video_id": "hv1"}}),  # generate
            _Resp(200, {"data": {"status": "completed", "video_url": "https://hg/vid"}}),
            _Resp(200, content=b"HEYGENMP4"),  # download
        ]
    )
    av._heygen_render(
        client,
        api_key="k",
        avatar_id="av",
        voice_id="vo",
        text="hello world",
        out_path=out,
        poll_timeout_s=30,
    )
    assert out.read_bytes() == b"HEYGENMP4"
    char = client.calls[0][2]["json"]["video_inputs"][0]["character"]
    assert char["avatar_id"] == "av"


def test_heygen_render_requires_ids(tmp_path: Path):
    with pytest.raises(av.AvatarError):
        av._heygen_render(
            _FakeClient([]),
            api_key="k",
            avatar_id="",
            voice_id="",
            text="t",
            out_path=tmp_path / "x.mp4",
            poll_timeout_s=30,
        )


# ------------------------------------------------------------------ shared
def test_download_rejects_empty(tmp_path: Path):
    with pytest.raises(av.AvatarError):
        av._download(_FakeClient([_Resp(200, content=b"")]), "u", tmp_path / "x.mp4")


# ------------------------------------------------------ render_talking_head
def test_render_talking_head_guards(tmp_path: Path):
    audio = tmp_path / "n.mp3"
    audio.write_bytes(b"AUDIO")
    out = tmp_path / "x.mp4"
    with pytest.raises(av.AvatarError):  # d-id without key
        av.render_talking_head(
            _Settings(avatar_provider="d-id", d_id_api_key=""),
            audio_path=audio,
            text="t",
            out_path=out,
            client=_FakeClient([]),
        )
    with pytest.raises(av.AvatarError):  # heygen without key
        av.render_talking_head(
            _Settings(avatar_provider="heygen", heygen_api_key=""),
            audio_path=audio,
            text="t",
            out_path=out,
            client=_FakeClient([]),
        )
    with pytest.raises(av.AvatarError):  # unknown provider
        av.render_talking_head(
            _Settings(avatar_provider="wat"),
            audio_path=audio,
            text="t",
            out_path=out,
            client=_FakeClient([]),
        )


def test_render_talking_head_dispatches_d_id(tmp_path: Path):
    audio = tmp_path / "n.mp3"
    audio.write_bytes(b"AUDIO")
    out = tmp_path / "x.mp4"
    client = _FakeClient(
        [
            _Resp(201, {"url": "https://aud"}),
            _Resp(201, {"id": "t"}),
            _Resp(200, {"status": "done", "result_url": "https://v"}),
            _Resp(200, content=b"OK"),
        ]
    )
    provider = av.render_talking_head(
        _Settings(avatar_provider="d-id", d_id_api_key=TOKEN, avatar_image_url="https://f.jpg"),
        audio_path=audio,
        text="t",
        out_path=out,
        client=client,
    )
    assert provider == "d-id"
    assert out.read_bytes() == b"OK"
