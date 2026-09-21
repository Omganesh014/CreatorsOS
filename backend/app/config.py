import hashlib
import json
import secrets
from functools import lru_cache
from typing import Annotated

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """Env-driven settings.

    Reads `../.env` (repo root) or a local `.env` when present. Every value
    has a safe default so the skeleton runs without configuration.
    """

    app_version: str = "0.1.0"
    database_url: str = "postgresql+psycopg://creatoros:creatoros@localhost:5432/creatoros"
    redis_url: str = "redis://localhost:6379/0"
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:3000"]

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, v):
        if isinstance(v, str):
            v = v.strip()
            if v.startswith("["):
                try:
                    return json.loads(v)
                except json.JSONDecodeError:
                    return [v]
            return [o.strip() for o in v.split(",") if o.strip()]
        return v

    llm_provider: str = "auto"  # "auto" | "gemini" | "openai" | "groq"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    # Stronger tier for synthesis/critical stages (research, script, quality).
    gemini_model_strong: str = "gemini-2.5-pro"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o"
    openai_model_strong: str = "gpt-4o"
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    groq_model_strong: str = "llama-3.3-70b-versatile"
    mock_delay_ms: int = 200
    mock_mode: bool | None = None
    agent_timeout_s: int = 240
    circuit_breaker_threshold: int = 3

    # --- security (Phase 3) ---
    require_api_key: bool = True
    api_key_prefix: str = "cos_"
    bootstrap_api_key: str = ""
    rate_limit_enabled: bool = True
    rate_limit_runs: str = "10/minute"
    rate_limit_mutations: str = "60/minute"
    rate_limit_key_create: str = "10/hour"

    # --- user auth (OAuth/OIDC + sessions, Phase 5) ---
    # AUTH_MODE selects how callers authenticate:
    #   "dev"   – development: no login screen. Every caller is authenticated
    #             as a deterministic admin dev user (dev@creatoros.local), so
    #             project/run/artifact ownership code is still fully exercised.
    #   "oauth" – production: Google OIDC sign-in with server-side sessions.
    # Set GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET for the oauth mode.
    # Redirect URI defaults to <api-origin>/auth/callback; override for proxied
    # deployments (OAUTH_REDIRECT_URL).
    auth_mode: str = "dev"
    google_client_id: str = ""
    google_client_secret: str = ""
    oauth_redirect_url: str = ""
    # Secret used to sign media tokens; MUST be set in production alongside
    # OAuth (random per-process fallback means signed URLs die on restart).
    session_secret: str = ""
    session_ttl_s: int = 14 * 24 * 3600
    session_cookie_name: str = "creatoros_session"
    cookie_secure: bool = False  # True behind HTTPS
    # First OAuth user becomes admin automatically; admins see all projects.
    admin_emails: str = ""  # comma-separated allowlist of admin emails
    # Serve /media artifacts only to authenticated callers (session cookie,
    # API key header, or short-lived signed ?t= token).
    media_protected: bool = True
    media_token_ttl_s: int = 3600
    # Bearer/gated Prometheus exposition; empty = open (dev default).
    metrics_token: str = ""

    @property
    def active_llm_provider(self) -> str:
        provider = (self.llm_provider or "auto").lower()
        if provider != "auto":
            return provider
        if self.gemini_api_key:
            return "gemini"
        if self.openai_api_key:
            return "openai"
        if self.groq_api_key:
            return "groq"
        return "gemini"

    @property
    def is_portrait(self) -> bool:
        return self.video_orientation.lower() in ("portrait", "9:16", "vertical")

    @property
    def effective_render_dimensions(self) -> tuple[int, int]:
        w, h = self.render_width, self.render_height
        if self.is_portrait:
            return (min(w, h), max(w, h))
        return (max(w, h), min(w, h))

    @property
    def oauth_enabled(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret)

    @property
    def auth_secret(self) -> str:
        """Stable signing secret: explicit, else derived, else generated once.

        The generated fallback is cached process-wide so tokens signed before
        a restart verify after it (within one process lifetime). Production
        MUST set SESSION_SECRET (or BOOTSTRAP_API_KEY) for cross-process
        stability — e.g. signed media URLs surviving multiple API workers.
        """
        global _fallback_auth_secret
        if self.session_secret:
            return self.session_secret
        if self.bootstrap_api_key:
            return hashlib.sha256(
                f"creatoros:{self.bootstrap_api_key}".encode()
            ).hexdigest()
        if _fallback_auth_secret is None:
            _fallback_auth_secret = secrets.token_hex(32)
        return _fallback_auth_secret

    def is_admin_email(self, email: str | None) -> bool:
        if not email:
            return False
        allowed = {e.strip().lower() for e in self.admin_emails.split(",") if e.strip()}
        return email.lower() in allowed

    # --- observability (Phase 4) ---
    log_format: str = "json"
    log_level: str = "INFO"
    sentry_dsn: str = ""
    sentry_traces_sample_rate: float = 0.05

    # --- result caching (Phase 4) ---
    result_cache_enabled: bool = True
    result_cache_ttl: int = 21_600
    tool_cache_ttl: int = 3_600

    # --- cost budgets (Phase 4) ---
    cost_budget_usd: float = 1.0

    # --- external tools (Phase 4) ---
    youtube_api_key: str = ""
    web_search_provider: str = "none"
    web_search_api_key: str = ""

    # --- evidence pipeline (research) ---
    research_max_rounds: int = 2
    research_queries_per_round: int = 3
    evidence_min_items: int = 4
    evidence_min_verified: int = 2

    # --- production gate (quality) ---
    quality_approve_threshold: int = 85
    quality_revise_threshold: int = 70

    # --- rendering (V3) ---
    # ElevenLabs TTS: key + default voice id (Rachel). Missing key -> chain
    # falls to edge-tts (free) and finally to synthetic beeps so the pipeline
    # still produces a playable MP4 in mock mode.
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = "21m00Tcm4TlvDq8ikWAM"
    # Microsoft Edge neural TTS (free, keyless, best-effort). Used when
    # ELEVENLABS_API_KEY is absent; see TtsAgent for the full chain.
    edge_tts_voice: str = "en-US-ChristopherNeural"
    # Pexels video search key; missing -> generated scene stills in mock mode.
    pexels_api_key: str = ""
    # Directory rendered artifacts (audio, stills, clips, final MP4) live in,
    # served back to the UI at /media. Relative to the backend working dir
    # (Docker mounts a named volume here).
    media_dir: str = "media"
    render_width: int = 1280
    render_height: int = 720
    video_orientation: str = "landscape"  # "landscape" (16:9) | "portrait" (9:16)

    # --- background music & audio mixing ---
    bg_music_enabled: bool = False
    bg_music_volume: float = 0.12
    bg_music_style: str = "ambient"
    bg_music_path: str = ""
    suno_api_key: str = ""

    # --- subtitle typography & STT alignment ---
    caption_font_size: int = 24
    caption_font_color: str = "&H00FFFFFF"
    caption_outline_color: str = "&H00000000"
    caption_outline_width: int = 2
    caption_alignment: int = 2
    stt_provider: str = "none"  # "none" | "groq" | "whisper"
    whisper_api_key: str = ""

    # --- YouTube upload (V3) ---
    # Direct upload runs in the UploadAgent, gated behind quality approval.
    # It uses an OAuth2 *installed-app* refresh token (headless, no browser at
    # run time): obtain it once with ``scripts/get_youtube_refresh_token.py``
    # and paste CLIENT_ID / CLIENT_SECRET / REFRESH_TOKEN below. When
    # ``youtube_upload_enabled`` is false (default) or any credential is
    # missing, the UploadAgent prepares the metadata package but does NOT
    # upload — so a misconfigured run can never surprise-publish a video.
    youtube_upload_enabled: bool = False
    youtube_client_id: str = ""
    youtube_client_secret: str = ""
    youtube_refresh_token: str = ""
    # Privacy of freshly uploaded videos: "private" | "unlisted" | "public".
    # Default "private" so uploads are never public without an explicit choice.
    youtube_privacy_status: str = "private"
    # Numeric YouTube category id (22 = People & Blogs, 27 = Education,
    # 28 = Science & Technology). See the categories list in the docs.
    youtube_category_id: str = "22"
    # Whether the uploaded video is "made for kids" (COPPA self-designation).
    youtube_made_for_kids: bool = False
    # Upload chunk size in bytes for the resumable session (8 MiB multiple).
    youtube_upload_chunk_bytes: int = 8 * 1024 * 1024

    # --- talking-head avatar (V3) ---
    # A single AI-presenter clip lip-synced to the narration replaces the
    # per-scene stock/still footage. Provider-agnostic: D-ID is implemented,
    # HeyGen is pluggable. Requires a real presenter face (image path or public
    # URL). When disabled, no key, or the render fails, the footage stage falls
    # back to the existing Pexels/stills path and quality records the degrade.
    avatar_enabled: bool = False
    avatar_provider: str = "d-id"  # "d-id" | "heygen"
    d_id_api_key: str = ""
    heygen_api_key: str = ""
    # Presenter face: a local image path OR a public image URL (one is enough).
    avatar_image_path: str = ""
    avatar_image_url: str = ""
    # Optional D-ID stock presenter id (used instead of a supplied image).
    avatar_presenter_id: str = ""
    # HeyGen avatar + voice ids (only used when avatar_provider == "heygen").
    heygen_avatar_id: str = ""
    heygen_voice_id: str = ""
    # Max seconds to poll a provider for the finished talking-head render.
    avatar_poll_timeout_s: int = 300

    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("auth_mode")
    @classmethod
    def _validate_auth_mode(cls, v: str) -> str:
        v = v.strip().lower()
        if v not in ("dev", "oauth"):
            raise ValueError("AUTH_MODE must be 'dev' or 'oauth'")
        return v

    @property
    def mock(self) -> bool:
        """Mock mode when forced, otherwise key-gated on `GEMINI_API_KEY`."""
        if self.mock_mode is not None:
            return self.mock_mode
        return not bool(self.gemini_api_key)


_fallback_auth_secret: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
