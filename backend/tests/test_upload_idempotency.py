"""Regression tests for upload idempotency — "it must never publish twice".

Publishing is the pipeline's only irreversible side effect, so these tests are
written around the one assertion that actually matters to a creator:

    len(fake_youtube.videos) == 1

Rather than a FIFO of canned responses, the fake below is a *stateful* model of
YouTube's resumable protocol (sessions, byte offsets, 308 probes, video
creation). That lets a test kill the client mid-upload, retry, and prove that
the second attempt lands on the *same* video instead of creating a new one —
which a response-queue fake cannot express.

Covered scenarios (the ones that used to be able to duplicate):
  1. success -> retry the stage           -> one video
  2. success but the worker dies after it -> retry -> one video (same id)
  3. the response is lost mid-flight      -> retry resumes, one video
  4. failure before any video existed     -> retry is allowed
  5. a concurrent second worker           -> stands down, one video
  6. a genuinely re-rendered video        -> separate upload allowed
  7. the API reports durable state and survives a stage re-run
"""

from collections.abc import Callable
from pathlib import Path

import pytest
from conftest import make_project
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import get_sessionmaker
from app.models import Project, Run
from app.pipeline import uploads
from app.pipeline.agents.upload import UploadAgent
from app.pipeline.youtube import (
    THUMBNAIL_URL,
    TOKEN_URL,
    UPLOAD_URL,
    query_resumable_status,
)

CHUNK = 262_144
VIDEO_BYTES = CHUNK * 2 + 1000  # 3 chunks: enough to die mid-upload


# --------------------------------------------------------------- fake YouTube
class _Resp:
    def __init__(self, status_code=200, json=None, text="", headers=None):
        self.status_code = status_code
        self._json = json or {}
        self.text = text
        self.headers = headers or {}

    def json(self):
        return self._json


class _LostResponse(RuntimeError):
    """The upload landed but the reply never came back (the nasty case)."""


class _FakeYouTube:
    """Stateful model of the resumable upload protocol.

    ``videos`` is the ground truth a test asserts on: one entry per video that
    actually came into existence on the channel.
    """

    def __init__(
        self,
        *,
        lose_response_at_byte: int | None = None,
        fail_token_refresh: int = 0,
    ):
        self.videos: list[str] = []
        self.sessions: dict[str, dict] = {}
        self.session_count = 0
        self.lose_response_at_byte = lose_response_at_byte
        # Number of leading token refreshes to reject, so a test can exercise
        # the real YouTubeError path instead of injecting the exception itself.
        self.fail_token_refresh = fail_token_refresh
        self.calls: list[tuple[str, str]] = []

    def expire_sessions(self) -> None:
        """Drop every resumable session, as YouTube does after ~a week."""
        self.sessions.clear()

    def _new_video(self) -> str:
        vid = f"VID{len(self.videos) + 1}"
        self.videos.append(vid)
        return vid

    def close(self):
        pass

    # -- transport
    def post(self, url, **kw):
        self.calls.append(("POST", url))
        if url == TOKEN_URL:
            if self.fail_token_refresh > 0:
                self.fail_token_refresh -= 1
                return _Resp(401, text="invalid_grant: token expired")
            return _Resp(200, {"access_token": "ya29.tok"})
        if url == UPLOAD_URL:
            self.session_count += 1
            session_url = f"https://upload.googleapis.com/sess/{self.session_count}"
            self.sessions[session_url] = {"received": 0, "video_id": None}
            return _Resp(200, headers={"Location": session_url})
        if url == THUMBNAIL_URL:
            return _Resp(200)
        raise AssertionError(f"unexpected POST {url}")  # pragma: no cover

    def put(self, url, **kw):
        self.calls.append(("PUT", url))
        session = self.sessions.get(url)
        if session is None:
            return _Resp(404, text="session not found")

        content_range = kw["headers"]["Content-Range"]
        size = int(content_range.rsplit("/", 1)[1])

        # An empty "bytes */size" PUT is a status probe, not data.
        if content_range.startswith("bytes */"):
            if session["video_id"]:
                return _Resp(200, {"id": session["video_id"]})
            if session["received"] == 0:
                return _Resp(308)
            return _Resp(308, headers={"Range": f"bytes=0-{session['received'] - 1}"})

        span = content_range[len("bytes ") :].split("/")[0]
        start, end = (int(x) for x in span.split("-"))
        assert start == session["received"], (
            f"resumed from the wrong offset: sent {start}, YouTube has {session['received']}"
        )
        session["received"] = end + 1

        if session["received"] >= size:
            session["video_id"] = self._new_video()
            if self.lose_response_at_byte is not None:
                # The video exists upstream, but the client never learns its id.
                raise _LostResponse("connection reset while awaiting the final response")
            return _Resp(200, {"id": session["video_id"]})

        if (
            self.lose_response_at_byte is not None
            and session["received"] >= self.lose_response_at_byte
        ):
            raise _LostResponse("connection reset mid-upload")
        return _Resp(308, headers={"Range": f"bytes=0-{end}"})


# ------------------------------------------------------------------- fixtures
@pytest.fixture()
def video(tmp_path: Path) -> Path:
    path = tmp_path / "runs" / "r" / "video.mp4"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"v" * VIDEO_BYTES)
    return path


@pytest.fixture()
def run_id(client: TestClient, auth_headers: dict[str, str]) -> str:
    """A committed Project+Run.

    Depends on ``client`` so the tables exist, and uses a real run row so
    ``video_uploads.run_id`` satisfies its foreign key — SQLite does not enforce
    that here, but Postgres does in production.
    """
    project = make_project(client, auth_headers)
    session = get_sessionmaker()()
    try:
        run = Run(project_id=project["id"], status="running")
        session.add(run)
        session.commit()
        return run.id
    finally:
        session.close()


def _settings(media_dir: Path) -> Settings:
    # _env_file=None so a developer's real .env (possibly holding live YouTube
    # credentials) can never leak into a test that talks to a fake channel.
    return Settings(
        _env_file=None,
        youtube_upload_enabled=True,
        youtube_client_id="cid",
        youtube_client_secret="secret",
        youtube_refresh_token="refresh",
        youtube_upload_chunk_bytes=CHUNK,
        media_dir=str(media_dir),
    )


@pytest.fixture()
def make_agent(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, run_id: str
) -> Callable[[_FakeYouTube], UploadAgent]:
    """Build an UploadAgent wired to a fake transport, as the orchestrator does."""
    from app.pipeline import youtube as youtube_mod

    real_upload = youtube_mod.upload_to_youtube

    def _build(fake: _FakeYouTube) -> UploadAgent:
        # The agent imports upload_to_youtube inside real(), so patching the
        # module attribute takes effect while still exercising the real resume
        # logic — only the HTTP client is replaced.
        monkeypatch.setattr(
            youtube_mod, "upload_to_youtube", lambda **kw: real_upload(client=fake, **kw)
        )
        monkeypatch.setattr(
            "app.pipeline.agents.upload.get_settings", lambda: _settings(tmp_path)
        )
        agent = UploadAgent()
        agent.run_id = run_id
        agent.media_dir = str(tmp_path)
        return agent

    return _build


@pytest.fixture()
def agent(make_agent, video: Path) -> tuple[UploadAgent, _FakeYouTube]:
    fake = _FakeYouTube()
    return make_agent(fake), fake


def _context(video: Path) -> dict:
    rel = video.relative_to(video.parents[2]).as_posix()
    return {
        "script": {"title": "Real title"},
        "seo": {"title": "SEO title", "description": "desc", "tags": ["a", "b"]},
        "render": {"video_url": f"/media/{rel}"},
        "thumbnail": {},
    }


CONFIG = {"upload_time": "18:00"}


# ------------------------------------------------- state machine (no network)
def test_idempotency_key_is_content_addressed(tmp_path: Path):
    a = tmp_path / "a.mp4"
    b = tmp_path / "b.mp4"
    a.write_bytes(b"same")
    b.write_bytes(b"same")
    different = tmp_path / "c.mp4"
    different.write_bytes(b"edited")

    # Same run + same bytes => the same logical publish.
    assert uploads.compute_idempotency_key("run1", a) == uploads.compute_idempotency_key(
        "run1", b
    )
    # A re-render is a different publish...
    assert uploads.compute_idempotency_key("run1", a) != uploads.compute_idempotency_key(
        "run1", different
    )
    # ...and so is the same video produced by a different run.
    assert uploads.compute_idempotency_key("run2", a) != uploads.compute_idempotency_key(
        "run1", a
    )


def test_claim_short_circuits_once_uploaded(run_id: str, video: Path):
    key = uploads.compute_idempotency_key(run_id, video)

    first = uploads.claim(run_id, key, video_path=video, video_bytes=VIDEO_BYTES)
    assert first.decision == uploads.UPLOAD
    assert first.attempts == 1

    uploads.mark_uploaded(key, video_id="VID1", video_url="u", studio_url="s")

    second = uploads.claim(run_id, key)
    assert second.decision == uploads.ALREADY_UPLOADED
    assert second.is_duplicate is True
    assert second.video_id == "VID1"
    # A short-circuited claim must not look like a new attempt.
    assert second.attempts == 1


def test_claim_resumes_a_recorded_session(run_id: str, video: Path):
    key = uploads.compute_idempotency_key(run_id, video)
    uploads.claim(run_id, key)
    uploads.record_session(key, "https://upload.googleapis.com/sess/1")

    resumed = uploads.claim(run_id, key)
    assert resumed.decision == uploads.RESUME
    assert resumed.session_url == "https://upload.googleapis.com/sess/1"
    assert resumed.attempts == 2


def test_claim_allows_retry_after_failure_with_no_video(run_id: str, video: Path):
    key = uploads.compute_idempotency_key(run_id, video)
    uploads.claim(run_id, key)
    uploads.mark_failed(key, "token refresh failed (400)")

    again = uploads.claim(run_id, key)
    assert again.decision == uploads.UPLOAD  # nothing was published; retry freely
    assert again.attempts == 2
    assert again.error is None  # the stale error is cleared on a new attempt


def test_second_worker_stands_down_while_a_claim_is_live(run_id: str, video: Path):
    """The narrow race: two workers, neither has a session URL to resume."""
    key = uploads.compute_idempotency_key(run_id, video)

    first = uploads.claim(run_id, key)
    assert first.decision == uploads.UPLOAD

    second = uploads.claim(run_id, key)
    assert second.decision == uploads.BUSY
    assert second.may_upload is False


def test_expired_lease_lets_a_later_attempt_take_over(run_id: str, video: Path):
    key = uploads.compute_idempotency_key(run_id, video)
    uploads.claim(run_id, key)

    # Same state, but the previous attempt is now provably dead.
    taken_over = uploads.claim(run_id, key, lease_seconds=0.0)
    assert taken_over.decision == uploads.UPLOAD


def test_mark_failed_never_demotes_a_published_upload(run_id: str, video: Path):
    """A late error (e.g. thumbnail) must not make a live video look unpublished."""
    key = uploads.compute_idempotency_key(run_id, video)
    uploads.claim(run_id, key)
    uploads.mark_uploaded(key, video_id="VID1")

    uploads.mark_failed(key, "thumbnail set exploded")

    record = uploads.get_for_run(run_id)
    assert record is not None
    assert record.published is True
    assert record.video_id == "VID1"
    assert uploads.claim(run_id, key).decision == uploads.ALREADY_UPLOADED


def test_mark_uploaded_refuses_to_overwrite_a_different_video_id(run_id: str, video: Path):
    key = uploads.compute_idempotency_key(run_id, video)
    uploads.claim(run_id, key)
    uploads.mark_uploaded(key, video_id="VID1")
    uploads.mark_uploaded(key, video_id="VID_OTHER")  # must be ignored

    assert uploads.get_for_run(run_id).video_id == "VID1"


def test_racing_insert_is_resolved_by_the_unique_constraint(
    run_id: str, video: Path, monkeypatch: pytest.MonkeyPatch
):
    """Force the IntegrityError path: a worker whose initial SELECT missed the row."""
    key = uploads.compute_idempotency_key(run_id, video)
    uploads.claim(run_id, key)
    uploads.mark_uploaded(key, video_id="VID1")

    real_fetch = uploads._fetch
    seen = {"n": 0}

    def blind_first_fetch(db, k):
        seen["n"] += 1
        return None if seen["n"] == 1 else real_fetch(db, k)

    monkeypatch.setattr(uploads, "_fetch", blind_first_fetch)

    claim = uploads.claim(run_id, key)
    # The INSERT collided; we read the winner's row instead of uploading.
    assert claim.decision == uploads.ALREADY_UPLOADED
    assert claim.video_id == "VID1"


# --------------------------------------------------- resumable status probing
def test_query_resumable_status_reports_completion_and_offset():
    fake = _FakeYouTube()
    session_url = fake.post(UPLOAD_URL).headers["Location"]

    probe = query_resumable_status(fake, session_url, VIDEO_BYTES)
    assert probe == {"done": False, "video": None, "next_byte": 0}

    fake.sessions[session_url]["received"] = CHUNK
    assert query_resumable_status(fake, session_url, VIDEO_BYTES)["next_byte"] == CHUNK

    fake.sessions[session_url]["video_id"] = "VID9"
    done = query_resumable_status(fake, session_url, VIDEO_BYTES)
    assert done["done"] is True
    assert done["video"] == {"id": "VID9"}


def test_query_resumable_status_flags_an_ambiguous_missing_session():
    from app.pipeline.youtube import YouTubeSessionGone

    with pytest.raises(YouTubeSessionGone):
        query_resumable_status(_FakeYouTube(), "https://upload.googleapis.com/gone", 10)


# ----------------------------------------------------- the agent, end to end
def test_upload_then_retry_publishes_exactly_one_video(agent, video: Path):
    """Scenario 1 + 2: a completed upload, re-run the stage (or resume the run)."""
    upload_agent, fake = agent

    first = upload_agent.real(CONFIG, _context(video))
    assert first["status"] == "uploaded"
    assert first["video_id"] == "VID1"
    assert len(fake.videos) == 1

    # The worker died before the AgentResult was committed; the queue retries.
    second = upload_agent.real(CONFIG, _context(video))
    assert second["status"] == "uploaded"
    assert second["video_id"] == "VID1"  # the *same* video
    assert second["video_url"] == first["video_url"]
    assert len(fake.videos) == 1, "a retry created a duplicate video"
    assert fake.session_count == 1, "a retry opened a second upload session"


def test_lost_final_response_resumes_instead_of_reuploading(make_agent, video: Path):
    """Scenario 3 — the window that made duplicates possible.

    YouTube accepts every byte and creates the video, then the connection drops
    before the client sees the id. The retry must find that video, not make one.
    """
    fake = _FakeYouTube(lose_response_at_byte=VIDEO_BYTES)
    upload_agent = make_agent(fake)

    with pytest.raises(_LostResponse):
        upload_agent.real(CONFIG, _context(video))

    # Ground truth: the video *does* exist upstream, and we do not know its id.
    assert len(fake.videos) == 1
    record = uploads.get_for_run(upload_agent.run_id)
    assert record is not None
    assert record.has_session is True, "the session URL must be persisted before bytes"
    assert record.published is False

    # Retry: stop dropping responses, and let the probe reveal the truth.
    fake.lose_response_at_byte = None
    retried = upload_agent.real(CONFIG, _context(video))

    assert retried["status"] == "uploaded"
    assert retried["video_id"] == "VID1"
    assert len(fake.videos) == 1, "the retry published a duplicate video"
    assert fake.session_count == 1, "the retry opened a second session"
    assert uploads.get_for_run(upload_agent.run_id).published is True


def test_interrupted_midway_upload_resumes_from_the_right_offset(make_agent, video: Path):
    """A crash after some chunks: resume the session, never restart it."""
    fake = _FakeYouTube(lose_response_at_byte=CHUNK)
    upload_agent = make_agent(fake)

    with pytest.raises(_LostResponse):
        upload_agent.real(CONFIG, _context(video))
    assert fake.videos == []  # nothing published yet

    fake.lose_response_at_byte = None
    # The fake asserts the resumed offset matches its own byte count, so this
    # passing *is* the proof that we resumed rather than restarted.
    out = upload_agent.real(CONFIG, _context(video))

    assert out["status"] == "uploaded"
    assert len(fake.videos) == 1
    assert fake.session_count == 1


def test_failure_before_any_video_leaves_the_upload_retryable(make_agent, video: Path):
    """Scenario 4: a hard failure with nothing published must not block a retry."""
    fake = _FakeYouTube(fail_token_refresh=1)  # the real YouTubeError path
    upload_agent = make_agent(fake)

    draft = upload_agent.real(CONFIG, _context(video))
    assert draft["status"] == "prepared"  # degrades, never fails the run
    assert draft["video_id"] is None
    assert fake.videos == []
    assert uploads.get_for_run(upload_agent.run_id).status == "failed"

    out = upload_agent.real(CONFIG, _context(video))
    assert out["status"] == "uploaded"
    assert out["video_id"] == "VID1"
    assert len(fake.videos) == 1


def test_a_rerendered_video_is_a_separate_publish(agent, video: Path):
    """Scenario 6: different bytes = a real edit, so a new upload is allowed."""
    upload_agent, fake = agent

    first = upload_agent.real(CONFIG, _context(video))
    assert first["video_id"] == "VID1"

    video.write_bytes(b"e" * (VIDEO_BYTES + 5))  # the render changed
    second = upload_agent.real(CONFIG, _context(video))

    assert second["video_id"] == "VID2"
    assert len(fake.videos) == 2
    assert len(uploads.list_for_run(upload_agent.run_id)) == 2


def test_a_busy_claim_makes_the_agent_prepare_a_draft(agent, video: Path):
    """Scenario 5: a live claim elsewhere means degrade, never race."""
    upload_agent, fake = agent
    key = uploads.compute_idempotency_key(upload_agent.run_id, video)
    uploads.claim(upload_agent.run_id, key)  # another worker got here first

    out = upload_agent.real(CONFIG, _context(video))

    assert out["status"] == "prepared"
    assert fake.videos == []
    assert fake.session_count == 0


def test_agent_refuses_to_publish_if_the_guard_cannot_be_written(
    agent, video: Path, monkeypatch: pytest.MonkeyPatch
):
    """No idempotency record => no publish. A missed upload beats a duplicate."""
    upload_agent, fake = agent

    def boom(*a, **kw):
        raise RuntimeError("database is down")

    monkeypatch.setattr(uploads, "claim", boom)

    out = upload_agent.real(CONFIG, _context(video))
    assert out["status"] == "prepared"
    assert fake.videos == []


def test_expired_session_fails_closed_instead_of_creating_a_second_video(make_agent, video: Path):
    """A missing session cannot prove that its prior upload never completed.

    The safe response is a prepared draft. A creator can inspect Studio before
    choosing a deliberate recovery action; automatic retry must never publish
    another video from this ambiguous state.
    """
    fake = _FakeYouTube(lose_response_at_byte=CHUNK)
    upload_agent = make_agent(fake)

    with pytest.raises(_LostResponse):
        upload_agent.real(CONFIG, _context(video))
    assert fake.videos == []
    assert uploads.get_for_run(upload_agent.run_id).has_session is True

    fake.lose_response_at_byte = None
    fake.expire_sessions()

    out = upload_agent.real(CONFIG, _context(video))
    assert out["status"] == "prepared"
    assert out["video_id"] is None
    assert fake.videos == [], "an ambiguous session must never open a new upload"
    assert fake.session_count == 1
    assert uploads.get_for_run(upload_agent.run_id).status == "failed"


def test_published_and_short_circuited_outputs_are_identical(agent, video: Path):
    """The retry path must be indistinguishable to the rest of the pipeline."""
    upload_agent, _ = agent

    fresh = upload_agent.real(CONFIG, _context(video))
    from_record = upload_agent.real(CONFIG, _context(video))

    assert from_record == fresh
    assert fresh["visibility"] == "private"
    assert fresh["studio_url"].endswith("/VID1/edit")


# --------------------------------------------------------------- the API path
def test_upload_endpoint_reports_durable_state(
    client: TestClient, run_id: str, video: Path, auth_headers: dict[str, str]
):
    assert (
        client.get(f"/runs/{run_id}/upload", headers=auth_headers).status_code == 404
    )
    assert client.get("/runs/does-not-exist/upload", headers=auth_headers).status_code == 404

    key = uploads.compute_idempotency_key(run_id, video)
    uploads.claim(run_id, key, video_path=video, video_bytes=VIDEO_BYTES)

    body = client.get(f"/runs/{run_id}/upload", headers=auth_headers).json()
    assert body["status"] == "uploading"
    assert body["published"] is False
    assert body["video_bytes"] == VIDEO_BYTES

    uploads.mark_uploaded(
        key,
        video_id="VID1",
        video_url="https://www.youtube.com/watch?v=VID1",
        studio_url="https://studio.youtube.com/video/VID1/edit",
        privacy_status="private",
    )

    body = client.get(f"/runs/{run_id}/upload", headers=auth_headers).json()
    assert body["published"] is True
    assert body["status"] == "uploaded"
    assert body["video_id"] == "VID1"
    assert body["idempotency_key"] == key
    assert body["uploaded_at"]


def test_publish_state_survives_deleting_the_upload_agent_result(run_id: str, video: Path):
    """regenerate-from-stage deletes AgentResult rows; the publish record stays.

    This is duplicate window #2: without video_uploads, dropping the upload
    result erased all memory of the publish.
    """
    from app.models import AgentResult

    key = uploads.compute_idempotency_key(run_id, video)
    uploads.claim(run_id, key)
    uploads.mark_uploaded(key, video_id="VID1")

    session = get_sessionmaker()()
    try:
        session.add(
            AgentResult(run_id=run_id, agent="upload", status="completed", output={})
        )
        session.commit()
        # What retry_agent(resume_from="upload") does:
        session.query(AgentResult).filter(AgentResult.run_id == run_id).delete()
        session.commit()
    finally:
        session.close()

    assert uploads.get_for_run(run_id).published is True
    assert uploads.claim(run_id, key).decision == uploads.ALREADY_UPLOADED


def test_deleting_a_run_cascades_to_its_uploads(run_id: str, video: Path):
    key = uploads.compute_idempotency_key(run_id, video)
    uploads.claim(run_id, key)

    session = get_sessionmaker()()
    try:
        run = session.get(Run, run_id)
        project = session.get(Project, run.project_id)
        session.delete(project)  # cascades project -> runs -> uploads
        session.commit()
    finally:
        session.close()

    assert uploads.get_for_run(run_id) is None
