import json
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

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    # Stronger tier for synthesis/critical stages (research, script, quality).
    gemini_model_strong: str = "gemini-2.5-pro"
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

    @property
    def mock(self) -> bool:
        """Mock mode when forced, otherwise key-gated on `GEMINI_API_KEY`."""
        if self.mock_mode is not None:
            return self.mock_mode
        return not bool(self.gemini_api_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()
