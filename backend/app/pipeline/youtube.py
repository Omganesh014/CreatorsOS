"""Direct YouTube upload via the Data API v3 (resumable) + OAuth2 refresh token.

Design notes
------------
* **Headless auth.** The worker uploads with an OAuth2 *installed-app* refresh
  token (obtained once, offline, via ``scripts/get_youtube_refresh_token.py``).
  At run time we exchange the refresh token for a short-lived access token — no
  browser, no interactive consent. This matches the ``YOUTUBE_CLIENT_ID`` /
  ``YOUTUBE_CLIENT_SECRET`` / ``YOUTUBE_REFRESH_TOKEN`` settings.
* **No new dependencies.** We use ``httpx`` (already a dependency) instead of
  google-api-python-client, mirroring the thin HTTP wrappers used elsewhere
  (ElevenLabs, Pexels). The upload is a standard resumable session: initiate ->
  PUT chunks -> 200/201 with the video resource.
* **Testable.** The three HTTP operations each take an injected client, so the
  chunking and token logic can be unit-tested with a fake client (no network).

The public entry point is :func:`upload_to_youtube`.
"""

from __future__ import annotations

import logging
import mimetypes
from collections.abc import Callable
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

TOKEN_URL = "https://oauth2.googleapis.com/token"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
THUMBNAIL_URL = "https://www.googleapis.com/upload/youtube/v3/thumbnails/set"
WATCH_URL = "https://www.youtube.com/watch?v={video_id}"
STUDIO_URL = "https://studio.youtube.com/video/{video_id}/edit"

# The single OAuth scope the upload needs. Keep in sync with the helper script.
YOUTUBE_UPLOAD_SCOPE = "https://www.googleapis.com/auth/youtube.upload"

VALID_PRIVACY = ("private", "unlisted", "public")


class YouTubeError(RuntimeError):
    """Raised when a YouTube API call fails; the UploadAgent degrades to a draft."""


class YouTubeSessionGone(YouTubeError):
    """A stored resumable session has expired (404/410).

    This is deliberately distinct from a generic failure. A missing session
    does *not* prove that no video was created: the final response could have
    been lost after YouTube accepted the bytes. The caller must fail closed
    rather than opening a new session and risking a duplicate publish.
    """


def refresh_access_token(
    client: Any,
    client_id: str,
    client_secret: str,
    refresh_token: str,
) -> str:
    """Exchange a stored refresh token for a short-lived access token."""
    resp = client.post(
        TOKEN_URL,
        data={
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
    )
    if resp.status_code != 200:
        raise YouTubeError(f"token refresh failed ({resp.status_code}): {resp.text[:200]}")
    token = resp.json().get("access_token")
    if not token:
        raise YouTubeError("token refresh returned no access_token")
    return token


def _snippet(
    title: str,
    description: str,
    tags: list[str],
    category_id: str,
    privacy_status: str,
    made_for_kids: bool,
) -> dict[str, Any]:
    """Build the ``videos.insert`` request body (snippet + status)."""
    if privacy_status not in VALID_PRIVACY:
        privacy_status = "private"
    return {
        "snippet": {
            # YouTube caps titles at 100 chars and descriptions at 5000.
            "title": (title or "Untitled")[:100],
            "description": (description or "")[:5000],
            "tags": [t for t in (tags or []) if t][:60],
            "categoryId": str(category_id or "22"),
        },
        "status": {
            "privacyStatus": privacy_status,
            "selfDeclaredMadeForKids": bool(made_for_kids),
        },
    }


def initiate_resumable(
    client: Any,
    access_token: str,
    body: dict[str, Any],
    file_size: int,
    content_type: str,
) -> str:
    """Open a resumable upload session; return its upload URL (Location)."""
    resp = client.post(
        UPLOAD_URL,
        params={"uploadType": "resumable", "part": "snippet,status"},
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Length": str(file_size),
            "X-Upload-Content-Type": content_type,
        },
        json=body,
    )
    if resp.status_code not in (200, 201):
        raise YouTubeError(
            f"resumable initiate failed ({resp.status_code}): {resp.text[:200]}"
        )
    location = resp.headers.get("location") or resp.headers.get("Location")
    if not location:
        raise YouTubeError("resumable initiate returned no upload URL")
    return location


def upload_chunks(
    client: Any,
    session_url: str,
    file_path: Path,
    file_size: int,
    chunk_bytes: int,
    *,
    start: int = 0,
) -> dict[str, Any]:
    """PUT the file to a resumable session in chunks; return the video resource.

    Google replies 308 (Resume Incomplete) after each accepted intermediate
    chunk and 200/201 with the video resource once the final chunk lands.
    ``start`` lets a resumed upload skip the bytes YouTube already has.
    """
    chunk_bytes = max(256 * 1024, chunk_bytes)  # API requires >= 256 KiB
    with file_path.open("rb") as fh:
        if start:
            fh.seek(start)
        while start < file_size:
            chunk = fh.read(chunk_bytes)
            if not chunk:
                break
            end = start + len(chunk) - 1
            resp = client.put(
                session_url,
                content=chunk,
                headers={
                    "Content-Length": str(len(chunk)),
                    "Content-Range": f"bytes {start}-{end}/{file_size}",
                },
            )
            if resp.status_code in (200, 201):
                return resp.json()
            if resp.status_code == 308:
                start = end + 1
                continue
            if resp.status_code in (404, 410):
                raise YouTubeSessionGone(
                    f"resumable session gone ({resp.status_code})"
                )
            raise YouTubeError(
                f"chunk upload failed ({resp.status_code}): {resp.text[:200]}"
            )
    raise YouTubeError("upload finished without a completion (200/201) response")


def query_resumable_status(
    client: Any,
    session_url: str,
    file_size: int,
) -> dict[str, Any]:
    """Probe an existing resumable session with an empty ``bytes */size`` PUT.

    Returns ``{"done": bool, "video": <resource|None>, "next_byte": int}``:
      * 200/201 → YouTube already finished this session; ``video`` is the
        resource and re-uploading would create a duplicate. Hand it back.
      * 308     → session live; ``next_byte`` is where to resume from (parsed
        from the ``Range`` header, which is exclusive-end, hence ``+1``).
      * 404/410 → session expired; raise :class:`YouTubeSessionGone`.
    """
    resp = client.put(
        session_url,
        headers={"Content-Length": "0", "Content-Range": f"bytes */{file_size}"},
    )
    if resp.status_code in (200, 201):
        return {"done": True, "video": resp.json(), "next_byte": file_size}
    if resp.status_code == 308:
        rng = resp.headers.get("range") or resp.headers.get("Range")
        next_byte = 0
        if rng and "-" in rng:
            try:
                next_byte = int(rng.rsplit("-", 1)[1]) + 1
            except ValueError:  # pragma: no cover - defensive
                next_byte = 0
        return {"done": False, "video": None, "next_byte": next_byte}
    if resp.status_code in (404, 410):
        raise YouTubeSessionGone(f"resumable session gone ({resp.status_code})")
    raise YouTubeError(
        f"resumable status probe failed ({resp.status_code}): {resp.text[:200]}"
    )


def set_thumbnail(
    client: Any,
    access_token: str,
    video_id: str,
    image_path: Path,
) -> bool:
    """Best-effort custom thumbnail set; never fatal to the upload."""
    content_type = mimetypes.guess_type(str(image_path))[0] or "image/png"
    resp = client.post(
        THUMBNAIL_URL,
        params={"videoId": video_id, "uploadType": "media"},
        headers={"Authorization": f"Bearer {access_token}", "Content-Type": content_type},
        content=image_path.read_bytes(),
    )
    if resp.status_code not in (200, 201):
        logger.warning(
            "youtube: thumbnail set failed (%s): %s", resp.status_code, resp.text[:200]
        )
        return False
    return True


def upload_to_youtube(
    *,
    client_id: str,
    client_secret: str,
    refresh_token: str,
    video_path: Path,
    title: str,
    description: str,
    tags: list[str],
    category_id: str = "22",
    privacy_status: str = "private",
    made_for_kids: bool = False,
    chunk_bytes: int = 8 * 1024 * 1024,
    thumbnail_path: Path | None = None,
    timeout_s: float = 600.0,
    client: Any = None,
    session_url: str | None = None,
    on_session: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Upload ``video_path`` to YouTube and (best-effort) set its thumbnail.

    Returns ``{"video_id", "url", "studio_url", "privacy_status", "resumed"}``.
    Raises :class:`YouTubeError` on any hard failure so the caller can degrade to
    a prepared draft. ``client`` may be injected for tests; otherwise an
    ``httpx.Client`` is created.

    Idempotency hooks (see :mod:`app.pipeline.uploads`):

    * ``session_url`` — resume a previously opened session instead of starting a
      new one. If YouTube reports it already complete we return the *original*
      video, which is what prevents a duplicate publish after a lost response.
    * ``on_session`` — called with the session URL the instant it is created, so
      the caller can persist it *before* any bytes are sent. If the worker dies
      mid-upload, that stored URL is the only thing standing between a retry and
      a second video.
    """
    if not (client_id and client_secret and refresh_token):
        raise YouTubeError("missing YouTube OAuth credentials")
    if not video_path.exists():
        raise YouTubeError(f"video file not found: {video_path}")

    file_size = video_path.stat().st_size
    if file_size <= 0:
        raise YouTubeError("video file is empty")
    content_type = mimetypes.guess_type(str(video_path))[0] or "video/mp4"

    owns_client = client is None
    if owns_client:
        import httpx

        client = httpx.Client(timeout=timeout_s)
    try:
        access_token = refresh_access_token(
            client, client_id, client_secret, refresh_token
        )
        body = _snippet(
            title, description, tags, category_id, privacy_status, made_for_kids
        )

        resource: dict[str, Any] | None = None
        start = 0
        resumed = False

        if session_url:
            resumed = True
            probe = query_resumable_status(client, session_url, file_size)
            if probe["done"]:
                logger.info("youtube: session already completed upstream; reusing existing video")
                resource = probe["video"]
            else:
                start = probe["next_byte"]
                logger.info("youtube: resuming upload at byte %d/%d", start, file_size)

        if session_url is None:
            session_url = initiate_resumable(
                client, access_token, body, file_size, content_type
            )
            if on_session is not None:
                on_session(session_url)

        if resource is None:
            resource = upload_chunks(
                client, session_url, video_path, file_size, chunk_bytes, start=start
            )

        video_id = resource.get("id")
        if not video_id:
            raise YouTubeError("upload succeeded but no video id returned")

        if thumbnail_path is not None and Path(thumbnail_path).exists():
            try:
                set_thumbnail(client, access_token, video_id, Path(thumbnail_path))
            except Exception as exc:  # noqa: BLE001 - thumbnail is non-fatal
                logger.warning("youtube: thumbnail set errored: %s", exc)

        return {
            "video_id": video_id,
            "url": WATCH_URL.format(video_id=video_id),
            "studio_url": STUDIO_URL.format(video_id=video_id),
            "privacy_status": body["status"]["privacyStatus"],
            "resumed": resumed,
        }
    finally:
        if owns_client:
            client.close()
