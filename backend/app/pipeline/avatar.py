"""Talking-head avatar rendering (provider-agnostic).

Turns the narration into a single AI-presenter clip that lip-syncs to the
audio, which the footage stage then uses in place of per-scene stock/stills.

Providers
---------
* **D-ID** (default, fully implemented): uploads the *real* narration audio
  (our ElevenLabs / edge-tts track) and a presenter face to D-ID, creates a
  ``/talks`` job, polls it, and downloads the finished MP4. Because it consumes
  our own audio, the avatar speaks in the exact voice the TTS stage produced.
* **HeyGen** (pluggable): generates from the narration *text* using a HeyGen
  avatar + voice (HeyGen cannot fetch our local audio track), then polls and
  downloads. Kept behind the same entry point so swapping providers is a
  settings change.

Everything degrades gracefully: any failure raises :class:`AvatarError`, and
the footage agent falls back to the existing Pexels/stills path (with an honest
quality-degradation note). A presenter face (``AVATAR_IMAGE_PATH`` or
``AVATAR_IMAGE_URL``) is required for D-ID; without it we raise rather than ship
a faceless clip.
"""

from __future__ import annotations

import base64
import logging
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

D_ID_BASE = "https://api.d-id.com"
HEYGEN_GENERATE_URL = "https://api.heygen.com/v2/video/generate"
HEYGEN_STATUS_URL = "https://api.heygen.com/v1/video_status.get"

POLL_INTERVAL_S = 3.0


class AvatarError(RuntimeError):
    """Raised when the talking-head clip cannot be produced (caller falls back)."""


# --------------------------------------------------------------------- D-ID
def _d_id_auth(api_key: str) -> str:
    """D-ID uses HTTP Basic. Dashboard keys are already base64(``email:password``);
    if the user pasted raw ``email:password`` we encode it for them."""
    key = api_key.strip()
    if ":" in key:  # raw credentials, not a base64 token (base64 has no ':')
        key = base64.b64encode(key.encode()).decode()
    return f"Basic {key}"


def _d_id_upload(client: Any, auth: str, field: str, path: Path, endpoint: str) -> str:
    """Upload a local asset (image/audio) to D-ID; return its hosted URL."""
    with path.open("rb") as fh:
        resp = client.post(
            f"{D_ID_BASE}/{endpoint}",
            headers={"Authorization": auth},
            files={field: (path.name, fh)},
        )
    if resp.status_code not in (200, 201):
        raise AvatarError(f"d-id {endpoint} upload failed ({resp.status_code}): {resp.text[:200]}")
    url = resp.json().get("url")
    if not url:
        raise AvatarError(f"d-id {endpoint} upload returned no url")
    return url


def _d_id_render(
    client: Any,
    *,
    api_key: str,
    audio_path: Path,
    image_path: str,
    image_url: str,
    out_path: Path,
    poll_timeout_s: float,
) -> None:
    """Full D-ID talk: resolve presenter -> upload audio -> create -> poll -> download."""
    if audio_path is None or not Path(audio_path).exists():
        raise AvatarError("d-id needs a narration audio track but none was found")

    auth = _d_id_auth(api_key)

    if image_url:
        source_url = image_url
    elif image_path and Path(image_path).exists():
        source_url = _d_id_upload(client, auth, "image", Path(image_path), "images")
    else:
        raise AvatarError(
            "d-id needs a presenter face: set AVATAR_IMAGE_URL (public) or "
            "AVATAR_IMAGE_PATH (local image file)"
        )

    hosted_audio = _d_id_upload(client, auth, "audio", Path(audio_path), "audios")

    create = client.post(
        f"{D_ID_BASE}/talks",
        headers={"Authorization": auth, "Content-Type": "application/json"},
        json={
            "source_url": source_url,
            "script": {"type": "audio", "audio_url": hosted_audio},
            "config": {"stitch": True},
        },
    )
    if create.status_code not in (200, 201):
        raise AvatarError(f"d-id create talk failed ({create.status_code}): {create.text[:200]}")
    talk_id = create.json().get("id")
    if not talk_id:
        raise AvatarError("d-id create talk returned no id")

    result_url = _poll_d_id(client, auth, talk_id, poll_timeout_s)
    _download(client, result_url, out_path)


def _poll_d_id(client: Any, auth: str, talk_id: str, poll_timeout_s: float) -> str:
    deadline = time.monotonic() + poll_timeout_s
    while time.monotonic() < deadline:
        resp = client.get(f"{D_ID_BASE}/talks/{talk_id}", headers={"Authorization": auth})
        if resp.status_code != 200:
            raise AvatarError(f"d-id poll failed ({resp.status_code}): {resp.text[:200]}")
        data = resp.json()
        status = data.get("status")
        if status == "done":
            url = data.get("result_url")
            if not url:
                raise AvatarError("d-id talk done but no result_url")
            return url
        if status in ("error", "rejected"):
            raise AvatarError(f"d-id talk {status}: {str(data.get('error'))[:200]}")
        time.sleep(POLL_INTERVAL_S)
    raise AvatarError("d-id talk timed out before completion")


# ------------------------------------------------------------------ HeyGen
def _heygen_render(
    client: Any,
    *,
    api_key: str,
    avatar_id: str,
    voice_id: str,
    text: str,
    out_path: Path,
    poll_timeout_s: float,
) -> None:
    """HeyGen v2 generate -> poll -> download. Uses HeyGen's own voice/TTS since
    it cannot consume our local narration audio track."""
    if not (avatar_id and voice_id):
        raise AvatarError("heygen needs HEYGEN_AVATAR_ID and HEYGEN_VOICE_ID")
    headers = {"X-Api-Key": api_key, "Content-Type": "application/json"}
    resp = client.post(
        HEYGEN_GENERATE_URL,
        headers=headers,
        json={
            "video_inputs": [
                {
                    "character": {"type": "avatar", "avatar_id": avatar_id},
                    "voice": {"type": "text", "voice_id": voice_id, "input_text": text[:1500]},
                }
            ],
            "dimension": {"width": 1280, "height": 720},
        },
    )
    if resp.status_code not in (200, 201):
        raise AvatarError(f"heygen generate failed ({resp.status_code}): {resp.text[:200]}")
    video_id = (resp.json().get("data") or {}).get("video_id")
    if not video_id:
        raise AvatarError("heygen generate returned no video_id")

    deadline = time.monotonic() + poll_timeout_s
    while time.monotonic() < deadline:
        status_resp = client.get(
            HEYGEN_STATUS_URL, params={"video_id": video_id}, headers={"X-Api-Key": api_key}
        )
        if status_resp.status_code != 200:
            raise AvatarError(
                f"heygen status failed ({status_resp.status_code}): {status_resp.text[:200]}"
            )
        data = (status_resp.json().get("data") or {})
        status = data.get("status")
        if status == "completed":
            url = data.get("video_url")
            if not url:
                raise AvatarError("heygen completed but no video_url")
            _download(client, url, out_path)
            return
        if status in ("failed", "error"):
            raise AvatarError(f"heygen video {status}: {str(data.get('error'))[:200]}")
        time.sleep(POLL_INTERVAL_S)
    raise AvatarError("heygen video timed out before completion")


# ----------------------------------------------------------------- shared
def _download(client: Any, url: str, out_path: Path) -> None:
    resp = client.get(url)
    if resp.status_code != 200 or not resp.content:
        raise AvatarError(f"failed to download avatar clip ({resp.status_code})")
    out_path.write_bytes(resp.content)
    if not out_path.exists() or out_path.stat().st_size == 0:
        raise AvatarError("downloaded avatar clip is empty")


def render_talking_head(
    settings: Any,
    *,
    audio_path: Path | None,
    text: str,
    out_path: Path,
    client: Any = None,
) -> str:
    """Render a talking-head MP4 to ``out_path``; return the provider used.

    Raises :class:`AvatarError` on any failure so the footage agent can fall
    back to stock/stills. ``client`` may be injected for tests.
    """
    provider = (settings.avatar_provider or "d-id").lower()
    owns_client = client is None
    if owns_client:
        import httpx

        client = httpx.Client(timeout=settings.avatar_poll_timeout_s, follow_redirects=True)
    try:
        if provider == "d-id":
            if not settings.d_id_api_key:
                raise AvatarError("avatar_provider is d-id but D_ID_API_KEY is empty")
            _d_id_render(
                client,
                api_key=settings.d_id_api_key,
                audio_path=audio_path,
                image_path=settings.avatar_image_path,
                image_url=settings.avatar_image_url,
                out_path=out_path,
                poll_timeout_s=settings.avatar_poll_timeout_s,
            )
        elif provider == "heygen":
            if not settings.heygen_api_key:
                raise AvatarError("avatar_provider is heygen but HEYGEN_API_KEY is empty")
            _heygen_render(
                client,
                api_key=settings.heygen_api_key,
                avatar_id=settings.heygen_avatar_id,
                voice_id=settings.heygen_voice_id,
                text=text,
                out_path=out_path,
                poll_timeout_s=settings.avatar_poll_timeout_s,
            )
        else:
            raise AvatarError(f"unknown avatar_provider {provider!r} (use 'd-id' or 'heygen')")
        return provider
    finally:
        if owns_client:
            client.close()
