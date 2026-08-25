"""Agent contracts: per-agent output models, validation, and the Agent base class."""

from abc import ABC, abstractmethod
from typing import Any, ClassVar

from pydantic import BaseModel, Field, ValidationError

from app.pipeline.evidence import VerifiedClaim
from app.pipeline.llm import LLM


class AgentContractError(Exception):
    """Raised when an agent's output does not match its declared contract."""


# Bumped to 2 by the evidence-pipeline upgrade: planner agent; research emits
# verified claims with per-evidence source quality; quality scores multiple
# dimensions on 0..100 and returns a decision. Old rows keep contract_version 1.
CONTRACT_VERSION = 2

# Tokens per single output value cap; curbs prompt bloat and oversized
# prior-output payloads that can smuggle prompt-injection content in.
MAX_CONTEXT_VALUE_CHARS = 4000


class TrendItem(BaseModel):
    title: str
    reason: str


class TrendOutput(BaseModel):
    trends: list[TrendItem]
    angle: str
    score: int = Field(ge=0, le=100)


class PlannerQuery(BaseModel):
    """One concrete search to execute. ``source`` in {"web", "youtube"}."""

    query: str
    rationale: str
    source: str = "web"
    priority: int = Field(ge=1, le=5)


class PlannerOutput(BaseModel):
    """The research plan: what to search for and why, before any search runs."""

    focus: str
    queries: list[PlannerQuery]


class Fact(BaseModel):
    claim: str
    source: str


class ResearchOutput(BaseModel):
    facts: list[Fact]
    claims: list[VerifiedClaim] = []
    summary: str


class CompetitorVideo(BaseModel):
    title: str
    channel: str
    strengths: list[str]
    weaknesses: list[str]


class CompetitorOutput(BaseModel):
    videos: list[CompetitorVideo]
    differentiator: str


class ScriptSection(BaseModel):
    heading: str
    body: str


class ScriptOutput(BaseModel):
    title: str
    sections: list[ScriptSection]
    hook: str
    cta: str


class SeoOutput(BaseModel):
    title: str
    description: str
    tags: list[str]
    keywords: list[str]
    category: str


class VoiceLine(BaseModel):
    text: str
    speaker: str
    tone: str


class VoiceOutput(BaseModel):
    lines: list[VoiceLine]
    narrator_style: str


class Scene(BaseModel):
    description: str
    duration_s: int
    visuals: list[str]


class VideoOutput(BaseModel):
    scenes: list[Scene]
    total_duration_s: int


class ThumbnailOutput(BaseModel):
    """Thumbnail concept + composed artifact from the best video frame.

    ``image_url`` points at the composited ``thumbnail.png``; ``source`` is
    "video-frame" when a real render frame was used, "gradient" when the
    agent fell back to a gradient canvas, or "concept" when ffmpeg was
    unavailable (no artifact written).
    """

    title_text: str
    style: str
    colors: list[str]
    composition: str
    image_url: str | None = None
    source: str = "concept"
    frame_time_s: float | None = None
    quadrant: str | None = None
    width: int = 1280
    height: int = 720


class QualityDimension(BaseModel):
    """One scored axis of the production gate (0..100)."""

    name: str
    score: int = Field(ge=0, le=100)
    note: str = ""


class QualityDegradation(BaseModel):
    """One honest note that a production component was degraded in real mode.

    ``component`` is the affected area ("Voice" | "Visual"), ``provider``
    the provider actually used, ``reason`` the human-readable why.
    """

    component: str
    provider: str
    reason: str


class QualityOutput(BaseModel):
    """Multi-dimension production gate.

    ``decision`` derives from the overall ``score``:
    score >= 85 -> "approve", 70..84 -> "revise", < 70 -> "regenerate".
    ``approved`` mirrors decision == "approve"; anything else blocks upload.

    ``degradation`` lists honest provider notes from real mode (synthetic
    beep TTS, all-generated footage): degraded components are score-capped
    at 40 and force a "revise" decision, so a run can never silently ship
    pretending it used premium providers.
    """

    dimensions: list[QualityDimension]
    score: int = Field(ge=0, le=100)
    decision: str  # "approve" | "revise" | "regenerate"
    issues: list[str]
    fixes: list[str]
    approved: bool
    degradation: list[QualityDegradation] = []


class TtsSegment(BaseModel):
    """One narration line timed within the assembled audio track."""

    index: int
    text: str
    start_s: float
    end_s: float


class TtsOutput(BaseModel):
    """Narration audio: a single track with per-line timing for captions."""

    audio_url: str | None = None
    duration_s: float
    voice: str
    # Provider actually used: "elevenlabs" | "edge-tts" | "synthetic".
    source: str = "synthetic"
    segments: list[TtsSegment] = []


class FootageClip(BaseModel):
    """One scene's visual source, already cut to its on-screen duration."""

    index: int
    url: str | None = None
    source: str  # "pexels" | "generated"
    duration_s: float
    description: str


class FootageOutput(BaseModel):
    clips: list[FootageClip]
    total_duration_s: float


class RenderOutput(BaseModel):
    """Final assembled MP4 with burned-in captions."""

    video_url: str | None = None
    duration_s: float
    width: int
    height: int
    captions: bool = True
    fps: int = 24
    captions_url: str | None = None


class UploadOutput(BaseModel):
    """Upload metadata + outcome.

    ``status`` is "uploaded" when the video was published to YouTube, else
    "prepared" (draft package only — no credentials, upload disabled, or a
    non-fatal upload error). ``video_id`` / ``studio_url`` are set only on a
    real upload; ``video_url`` then holds the public watch URL.
    """

    title: str
    description: str
    scheduled_time: str
    visibility: str
    video_url: str | None = None
    status: str = "prepared"
    video_id: str | None = None
    studio_url: str | None = None


AGENT_OUTPUTS: dict[str, type[BaseModel]] = {
    "trend": TrendOutput,
    "planner": PlannerOutput,
    "research": ResearchOutput,
    "competitor": CompetitorOutput,
    "script": ScriptOutput,
    "seo": SeoOutput,
    "voice": VoiceOutput,
    "video": VideoOutput,
    "tts": TtsOutput,
    "footage": FootageOutput,
    "render": RenderOutput,
    "thumbnail": ThumbnailOutput,
    "quality": QualityOutput,
    "upload": UploadOutput,
}


def validate_output(agent_name: str, output: Any) -> dict[str, Any]:
    """Validate an agent output against its contract; return it as a plain dict."""
    model = AGENT_OUTPUTS.get(agent_name)
    if model is None:
        raise AgentContractError(f"no contract registered for agent {agent_name!r}")
    try:
        return model.model_validate(output).model_dump()
    except ValidationError as exc:
        raise AgentContractError(
            f"agent {agent_name!r} returned output that violates its contract: {exc}"
        ) from exc


def _clean(value: Any) -> Any:
    """Strip control characters and cap string sizes for prompt embedding."""
    if isinstance(value, str):
        cleaned = "".join(ch for ch in value if ch >= " " or ch in "\n\t")
        return cleaned[:MAX_CONTEXT_VALUE_CHARS]
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    return value


class Agent(ABC):
    """A small, focused pipeline stage: (config, context) -> output dict."""

    name: ClassVar[str]
    description: ClassVar[str]
    contract_version: ClassVar[int] = CONTRACT_VERSION
    # Prompt version lineage, recorded per artifact so output regressions can
    # be traced to the exact prompt text + prompt_version used (see migration
    # 0005). Bump when `real_prompt`-shaped behavior changes materially.
    prompt_version: ClassVar[str] = "1.0"
    # Model routing: "default" uses the cheap/fast model, "strong" the
    # stronger one for synthesis/critical review stages (see LLM.model_for).
    model_tier: ClassVar[str] = "default"
    # Prior agent outputs this stage actually needs. ``None`` = all; ``()`` = none.
    input_keys: ClassVar[tuple[str, ...] | None] = None

    # Set by the orchestrator per run (used by render-stage agents: where to
    # write artifacts, and a callback for live progress events).
    run_id: str = ""
    media_dir: str = "media"
    on_progress: Any = None  # Callable[[float], None] | None

    def __init__(self, llm: LLM | None = None) -> None:
        self.llm = llm

    def report_progress(self, pct: float) -> None:
        """Best-effort live progress (0..100); the board renders it."""
        if self.on_progress is not None:
            self.on_progress(max(0.0, min(100.0, pct)))

    @abstractmethod
    def mock(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        """Deterministic sample output matching the contract (no network calls)."""

    def window_context(self, context: dict[str, Any]) -> dict[str, Any]:
        """Keep only the prior outputs this agent declares it needs."""
        if self.input_keys is None:
            windowed = context
        else:
            windowed = {key: context[key] for key in self.input_keys if key in context}
        return _clean(windowed)

    def gather_tools(self, config: dict[str, Any], context: dict[str, Any]) -> str:
        """Grounding gathered from external tools (best-effort). Base: none."""
        return ""

    def real_prompt(self, config: dict[str, Any], context: dict[str, Any]) -> str:
        """Prompt template for real (LLM) mode. Embeds the output contract."""
        from app.pipeline.prompts import build_prompt

        return build_prompt(
            name=self.name,
            description=self.description,
            config=_clean(config),
            context=self.window_context(context),
            evidence=self.gather_tools(config, context),
            schema=AGENT_OUTPUTS[self.name].model_json_schema(),
        )

    def real(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        """Run in real mode via the LLM client. Requires self.llm to be set."""
        if self.llm is None:
            raise AgentContractError(f"agent {self.name!r} has no LLM client in real mode")
        return self.llm.json(
            self.real_prompt(config, context),
            schema=AGENT_OUTPUTS[self.name],
            model=self.llm.model_for(self.model_tier),
        )

    def run(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    def __repr__(self) -> str:
        return f"<{type(self).__name__} {self.name!r}>"
