"""Agent registry and pipeline order, shared with the orchestrator."""

from app.pipeline.agents.competitor import CompetitorAgent
from app.pipeline.agents.planner import PlannerAgent
from app.pipeline.agents.quality import QualityAgent
from app.pipeline.agents.research import ResearchAgent
from app.pipeline.agents.script import ScriptAgent
from app.pipeline.agents.seo import SeoAgent
from app.pipeline.agents.thumbnail import ThumbnailAgent
from app.pipeline.agents.trend import TrendAgent
from app.pipeline.agents.upload import UploadAgent
from app.pipeline.agents.video import VideoAgent
from app.pipeline.agents.voice import VoiceAgent
from app.pipeline.base import Agent

AGENT_ORDER: list[str] = [
    "trend",
    "planner",
    "research",
    "competitor",
    "script",
    "seo",
    "voice",
    "video",
    "thumbnail",
    "quality",
    "upload",
]

_AGENTS: dict[str, type[Agent]] = {
    agent_class.name: agent_class
    for agent_class in (
        TrendAgent,
        PlannerAgent,
        ResearchAgent,
        CompetitorAgent,
        ScriptAgent,
        SeoAgent,
        VoiceAgent,
        VideoAgent,
        ThumbnailAgent,
        QualityAgent,
        UploadAgent,
    )
}

_UNKNOWN = ", ".join(a for a in AGENT_ORDER if a not in _AGENTS)
if _UNKNOWN:
    raise RuntimeError(f"pipeline agents declared but not implemented: {_UNKNOWN}")


def get_agent(name: str) -> Agent:
    if name not in _AGENTS:
        raise KeyError(f"no agent registered for {name!r}")
    return _AGENTS[name]()
