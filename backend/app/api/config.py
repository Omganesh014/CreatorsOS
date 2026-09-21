"""Configuration surfaces: a redacted readiness snapshot for the UI.

``GET /config/readiness`` answers the three questions a creator has before
pressing Generate: *am I running for real, which providers will run, and will
this actually upload?* It reports only booleans and non-secret scalars — never
a key, token, or credential value — so the frontend can show a "real-mode
readiness" panel safely. It is an open read (like ``/health`` and the run
endpoints): the panel is most useful *before* an API key is configured.
"""

from fastapi import APIRouter

from app.config import get_settings
from app.schemas import Readiness

router = APIRouter(prefix="/config", tags=["config"])


def _avatar_ready(settings) -> bool:  # type: ignore[no-untyped-def]
    """True when the avatar path has everything it needs to actually render.

    D-ID needs its key plus a presenter face (local path, public URL, or a
    stock presenter id). HeyGen needs its key plus an avatar id (it renders
    from text with its own voice, so no local face is required).
    """
    if not settings.avatar_enabled:
        return False
    if settings.avatar_provider == "heygen":
        return bool(settings.heygen_api_key and settings.heygen_avatar_id)
    # default / "d-id"
    has_face = bool(
        settings.avatar_image_path
        or settings.avatar_image_url
        or settings.avatar_presenter_id
    )
    return bool(settings.d_id_api_key and has_face)


@router.get("/readiness", response_model=Readiness)
def readiness() -> Readiness:
    """Redacted snapshot of mode + provider + upload readiness (no secrets)."""
    settings = get_settings()

    gemini = bool(settings.gemini_api_key)
    openai = bool(settings.openai_api_key)
    groq = bool(settings.groq_api_key)
    active_llm = settings.active_llm_provider
    llm_ready = (
        (active_llm == "gemini" and gemini)
        or (active_llm == "openai" and openai)
        or (active_llm == "groq" and groq)
    )
    elevenlabs = bool(settings.elevenlabs_api_key)
    pexels = bool(settings.pexels_api_key)
    avatar_ready = _avatar_ready(settings)

    youtube_creds = bool(
        settings.youtube_client_id
        and settings.youtube_client_secret
        and settings.youtube_refresh_token
    )
    youtube_ready = bool(settings.youtube_upload_enabled and youtube_creds)

    # Voice is "ready" whenever a non-synthetic source exists: ElevenLabs or
    # the free, keyless edge-tts fallback. Footage is "ready" when Pexels or
    # a working avatar can supply non-generated visuals. These mirror the
    # quality gate's honesty rule (synthetic voice / all-generated footage
    # block an upload).
    voice_ready = elevenlabs or True  # edge-tts is always available (best-effort)
    footage_ready = pexels or avatar_ready

    return Readiness(
        mock=settings.mock,
        llm_provider=active_llm,
        gemini=gemini,
        gemini_model=settings.gemini_model,
        gemini_model_strong=settings.gemini_model_strong,
        openai=openai,
        openai_model=settings.openai_model,
        groq=groq,
        groq_model=settings.groq_model,
        llm_ready=llm_ready,
        elevenlabs=elevenlabs,
        edge_tts=True,
        voice_ready=voice_ready,
        pexels=pexels,
        avatar_enabled=settings.avatar_enabled,
        avatar_provider=settings.avatar_provider,
        avatar_ready=avatar_ready,
        footage_ready=footage_ready,
        video_orientation=settings.video_orientation,
        bg_music_enabled=settings.bg_music_enabled,
        stt_provider=settings.stt_provider,
        youtube_upload_enabled=settings.youtube_upload_enabled,
        youtube_ready=youtube_ready,
        youtube_privacy_status=settings.youtube_privacy_status,
        can_upload=youtube_ready,
        quality_approve_threshold=settings.quality_approve_threshold,
        quality_revise_threshold=settings.quality_revise_threshold,
        cost_budget_usd=settings.cost_budget_usd,
        render_width=settings.render_width,
        render_height=settings.render_height,
    )
