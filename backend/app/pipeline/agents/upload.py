"""Upload agent: builds the final metadata package and (in real mode, when
enabled) publishes the rendered video to YouTube.

Gating — a real upload happens only when *all* of these hold:
  * the run is in real mode (the orchestrator calls ``real()`` only then);
  * quality approved the package (the orchestrator's content-policy gate
    fails the run before upload otherwise);
  * ``YOUTUBE_UPLOAD_ENABLED`` is true and the OAuth credentials are set.

Otherwise the agent returns a *prepared* draft (``status="prepared"``,
``video_url=None``) — so a misconfigured or mock run can never surprise-publish.
Any upload error also degrades to a prepared draft rather than failing the run.

**At most once.** A real upload is guarded by the durable state machine in
:mod:`app.pipeline.uploads`: the intent is committed before the network call, the
resumable session URL is persisted before any bytes move, and a run that already
published returns its existing ``video_id`` instead of uploading again. If the
guard itself cannot be written, the agent degrades to a draft rather than
publishing unprotected — a missed upload is recoverable, a duplicate is not.
"""

import logging
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.pipeline.base import Agent

logger = logging.getLogger(__name__)


class UploadAgent(Agent):
    name = "upload"
    description = "Prepares the upload package and, when enabled, publishes to YouTube."
    # script/seo -> metadata; render -> the MP4 to upload; thumbnail -> custom
    # thumbnail. (Not cached in practice: the render/thumbnail URLs in this
    # window are per-run, so the result-cache key is unique to each run.)
    input_keys = ("script", "seo", "render", "thumbnail")

    def _metadata(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        script = context.get("script") or {}
        seo = context.get("seo") or {}
        return {
            "title": seo.get("title") or script.get("title") or "Untitled",
            "description": seo.get("description") or "",
            "tags": [t for t in (seo.get("tags") or []) if t],
            "scheduled_time": config.get("upload_time", ""),
        }

    def _media_path(self, media_dir: str, url: str | None) -> Path | None:
        if not url or not url.startswith("/media/"):
            return None
        path = (Path(media_dir) / url[len("/media/"):]).resolve()
        return path if path.exists() else None

    def mock(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        meta = self._metadata(config, context)
        return {
            "title": meta["title"],
            "description": meta["description"],
            "scheduled_time": meta["scheduled_time"],
            "visibility": "private",
            "video_url": None,
            "status": "prepared",
            "video_id": None,
            "studio_url": None,
        }

    def real(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        settings = get_settings()
        meta = self._metadata(config, context)
        privacy = settings.youtube_privacy_status

        draft: dict[str, Any] = {
            "title": meta["title"],
            "description": meta["description"],
            "scheduled_time": meta["scheduled_time"],
            "visibility": privacy,
            "video_url": None,
            "status": "prepared",
            "video_id": None,
            "studio_url": None,
        }

        creds = bool(
            settings.youtube_client_id
            and settings.youtube_client_secret
            and settings.youtube_refresh_token
        )
        if not settings.youtube_upload_enabled or not creds:
            if settings.youtube_upload_enabled and not creds:
                logger.warning(
                    "upload: YOUTUBE_UPLOAD_ENABLED is set but credentials are "
                    "incomplete; preparing draft only"
                )
            return draft

        render = context.get("render") or {}
        video_path = self._media_path(settings.media_dir, render.get("video_url"))
        if video_path is None:
            logger.warning("upload: no rendered video available; preparing draft only")
            return draft

        thumbnail = context.get("thumbnail") or {}
        thumb_path = self._media_path(settings.media_dir, thumbnail.get("image_url"))

        from app.pipeline import uploads as upload_store
        from app.pipeline.youtube import YouTubeError, upload_to_youtube

        # --- Idempotency boundary -------------------------------------------
        # Everything above is cheap and repeatable. From here on we are about to
        # touch the creator's channel, so first ask what we durably know about
        # this exact (run, video bytes) pair. See app/pipeline/uploads.py.
        key = upload_store.compute_idempotency_key(self.run_id, video_path)
        try:
            claim = upload_store.claim(
                self.run_id,
                key,
                video_path=str(video_path),
                video_bytes=video_path.stat().st_size,
                privacy_status=privacy,
            )
        except Exception as exc:  # noqa: BLE001
            # Without a durable claim we cannot promise "at most once", and a
            # duplicate publish is worse than a missed one. Degrade to a draft.
            logger.error(
                "upload: could not claim upload for run %s (%s); refusing to "
                "publish without idempotency protection",
                self.run_id,
                exc,
            )
            return draft

        if claim.is_duplicate:
            logger.info(
                "upload: run %s already published %s; returning the existing video",
                self.run_id,
                claim.video_id,
            )
            return self._published(meta, claim.privacy_status or privacy, {
                "url": claim.video_url,
                "video_id": claim.video_id,
                "studio_url": claim.studio_url,
            })

        if not claim.may_upload:
            # Another attempt holds the claim (see uploads.BUSY). Publishing now
            # could produce a second video, so hand back a draft instead.
            logger.warning(
                "upload: run %s upload already in flight elsewhere; preparing draft only",
                self.run_id,
            )
            return draft

        try:
            result = upload_to_youtube(
                client_id=settings.youtube_client_id,
                client_secret=settings.youtube_client_secret,
                refresh_token=settings.youtube_refresh_token,
                video_path=video_path,
                title=meta["title"],
                description=meta["description"],
                tags=meta["tags"],
                category_id=settings.youtube_category_id,
                privacy_status=privacy,
                made_for_kids=settings.youtube_made_for_kids,
                chunk_bytes=settings.youtube_upload_chunk_bytes,
                thumbnail_path=thumb_path,
                # Resume an interrupted session rather than creating a 2nd video.
                session_url=claim.session_url,
                # Persist the session URL *before* any bytes are sent, so a
                # crash mid-upload is recoverable instead of duplicating.
                on_session=lambda url: upload_store.record_session(key, url),
            )
        except YouTubeError as exc:
            upload_store.mark_failed(key, str(exc))
            logger.warning("upload: YouTube upload failed (%s); returning prepared draft", exc)
            return draft

        video_id = result.get("video_id")
        if video_id:
            # Committed before we return, so the orchestrator crashing between
            # here and the AgentResult insert can no longer cause a re-upload.
            upload_store.mark_uploaded(
                key,
                video_id=video_id,
                video_url=result.get("url"),
                studio_url=result.get("studio_url"),
                privacy_status=result.get("privacy_status", privacy),
            )

        logger.info(
            "upload: published %s (%s)%s",
            video_id,
            result.get("url"),
            " [resumed]" if result.get("resumed") else "",
        )
        return self._published(meta, result.get("privacy_status", privacy), result)

    def _published(
        self, meta: dict[str, Any], visibility: str, result: dict[str, Any]
    ) -> dict[str, Any]:
        """Shape an ``uploaded`` output — used for both fresh and existing videos."""
        return {
            "title": meta["title"],
            "description": meta["description"],
            "scheduled_time": meta["scheduled_time"],
            "visibility": visibility,
            "video_url": result.get("url"),
            "status": "uploaded",
            "video_id": result.get("video_id"),
            "studio_url": result.get("studio_url"),
        }
