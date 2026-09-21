"""Evidence pipeline: source scoring, verification, research loop, and
the planner/quality agents behind the CONTRACT_VERSION=2 upgrade."""

import time

import pytest
from conftest import make_project

from app.config import Settings
from app.pipeline.agents.quality import QualityAgent
from app.pipeline.agents.research import ResearchAgent
from app.pipeline.base import ResearchOutput, validate_output
from app.pipeline.evidence import (
    CoverageVerdict,
    EvidenceItem,
    coverage_verdict,
    dedup,
    from_web_hits,
    from_youtube_hits,
    source_quality,
    verify_claims,
)
from app.pipeline.registry import get_agent

CONFIG = {
    "name": "Test project",
    "niche": "AI tools for creators",
    "length_minutes": 10,
    "style": "educational",
    "audience": "beginner creators",
    "language": "English",
    "upload_time": "18:00",
}


def _settings(**overrides) -> Settings:
    base = Settings(_env_file=None)
    for key, value in overrides.items():
        setattr(base, key, value)
    return base


# --- source quality scoring --------------------------------------------------


def test_source_quality_known_domain_and_tld_fallback():
    assert source_quality("https://www.nytimes.com/story") == 0.86
    assert source_quality("https://example.org/doc") == 0.60
    assert source_quality("https://random-nonexistent.io/x") == 0.55


def test_source_quality_recency_adjusts_score():
    fresh = source_quality("https://reuters.com/a", "2026-08-01T00:00:00Z")
    stale = source_quality("https://reuters.com/a", "2000-01-01T00:00:00Z")
    assert fresh == pytest.approx(0.96)
    assert stale == pytest.approx(0.75)


def test_source_quality_social_domains_capped():
    assert source_quality("https://x.com/post", "2026-08-01T00:00:00Z") <= 0.45


def test_dedup_by_url_and_title():
    items = [
        EvidenceItem(source="Same title", url="https://example.com/a"),
        EvidenceItem(source="Same title", url="https://example.com/b"),
        EvidenceItem(source="Other", url="https://example.com/c"),
    ]
    unique = dedup(items)
    # the duplicate title is dropped; the "Other" item stays
    assert len(unique) == 2
    assert {i.url for i in unique} == {"https://example.com/a", "https://example.com/c"}

    url_dupes = [
        EvidenceItem(source="First", url="https://example.com/a"),
        EvidenceItem(source="Second", url="https://example.com/a"),
    ]
    assert len(dedup(url_dupes)) == 1
    assert dedup(url_dupes)[0].source == "First"


def test_from_web_hits_filters_urless_and_scores():
    hits = [
        {"title": "A", "url": "https://reuters.com/1", "snippet": "x"},
        {"title": "no url"},
    ]
    items = from_web_hits(hits)
    assert len(items) == 1
    # no published_at in the hit -> base score, no recency adjustment
    assert items[0].quality == pytest.approx(0.88)


def test_from_youtube_hits_builds_watch_url():
    items = from_youtube_hits([{"title": "V", "channel": "C", "video_id": "abc"}])
    assert len(items) == 1
    assert items[0].url == "https://www.youtube.com/watch?v=abc"
    assert items[0].kind == "youtube"


# --- cross-source verification ----------------------------------------------


def _claim_payload(urls: list[tuple[str, str]]) -> list[dict]:
    return [
        {
            "claim": "the claim",
            "evidence": [
                {"url": url, "published_at": published, "excerpt": "e"}
                for url, published in urls
            ],
        }
    ]


def test_verify_claims_two_independent_domains_verified():
    claims = _claim_payload(
        [
            ("https://reuters.com/a", "2026-06-01T00:00:00Z"),
            ("https://www.bbc.com/b", "2026-06-01T00:00:00Z"),
        ]
    )
    verified = verify_claims(claims)
    assert len(verified) == 1
    assert verified[0].verified is True
    assert "2 independent domains" in verified[0].reasons
    # confidence is recomputed from the cited sources, not the LLM
    assert verified[0].confidence == pytest.approx(0.97)


def test_verify_claims_single_high_trust_source_verified():
    claims = _claim_payload([("https://nytimes.com/a", "2026-06-01T00:00:00Z")])
    verified = verify_claims(claims)
    assert verified[0].verified is True
    assert "high-trust source" in verified[0].reasons


def test_verify_claims_single_weak_source_unverified():
    claims = _claim_payload([("https://medium.com/a", "2026-06-01T00:00:00Z")])
    verified = verify_claims(claims)
    assert verified[0].verified is False
    assert verified[0].reasons == []


def test_verify_claims_drops_claims_without_urls():
    claims = [{"claim": "no evidence at all", "evidence": []}]
    assert verify_claims(claims) == []


def test_coverage_verdict_thresholds():
    assert coverage_verdict(4, 2).sufficient is True
    assert coverage_verdict(3, 2).sufficient is False
    assert "too few sources gathered" in coverage_verdict(3, 2).gaps
    assert coverage_verdict(4, 1).sufficient is False
    assert isinstance(coverage_verdict(4, 2), CoverageVerdict)


# --- planner -----------------------------------------------------------------


def test_planner_mock_is_a_deterministic_plan():
    from app.pipeline.agents.planner import PlannerAgent

    plan = validate_output(
        "planner", PlannerAgent().mock(CONFIG, {"trend": {"angle": "angle x"}})
    )
    assert len(plan["queries"]) == 6
    assert plan["focus"]
    assert {q["source"] for q in plan["queries"]} <= {"web", "youtube"}
    assert all(1 <= q["priority"] <= 5 for q in plan["queries"])
    assert "angle x" in plan["focus"]


# --- research loop -----------------------------------------------------------


class StubLLM:
    def __init__(self, claims_payload: dict, coverage_sufficient: bool = False):
        self.claims_payload = claims_payload
        self.coverage_sufficient = coverage_sufficient
        self.calls: list[tuple[object | None, str]] = []

    def model_for(self, tier: str) -> str:
        return {"strong": "strong-model", "default": "flash-model"}[tier]

    def json(self, prompt: str, schema=None, model=None):
        self.calls.append((schema, model))
        if schema is ResearchOutput:
            return self.claims_payload
        if self.coverage_sufficient:
            return {"sufficient": True, "gaps": []}
        return {"sufficient": False, "gaps": ["niche-specific data"]}


def _planner_context() -> dict:
    from app.pipeline.agents.planner import PlannerAgent

    trend = {"angle": "angular"}
    return {"trend": trend, "planner": PlannerAgent().mock(CONFIG, {"trend": trend})}


def _runnable(llm: StubLLM, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("app.config.get_settings", lambda: _settings())
    monkeypatch.setattr(
        "app.pipeline.agents.research.web_search",
        lambda *a, **k: [
            {"title": "Reuters report", "url": "https://reuters.com/a", "snippet": "s"},
            {"title": "BBC explainer", "url": "https://www.bbc.com/b", "snippet": "s"},
        ],
    )
    monkeypatch.setattr("app.pipeline.agents.research.youtube_search", lambda *a, **k: [])
    return ResearchAgent(llm=llm)


def test_research_loop_stops_when_coverage_sufficient(monkeypatch):
    payload = {
        "facts": [{"claim": "adoption grew", "source": "Reuters"}],
        "summary": "summary",
        "claims": [
            {
                "claim": "adoption grew double-digit",
                "evidence": [
                    {"url": "https://reuters.com/a", "excerpt": "x"},
                    {"url": "https://www.bbc.com/b", "excerpt": "y"},
                ],
            },
            {
                "claim": "teams adopt early",
                "evidence": [
                    {"url": "https://nytimes.com/a", "excerpt": "z"},
                    {"url": "https://apnews.com/a", "excerpt": "w"},
                ],
            },
        ],
    }
    llm = StubLLM(payload, coverage_sufficient=True)
    agent = _runnable(llm, monkeypatch)

    output = agent.real(CONFIG, _planner_context())

    # two verified claims + 6 items satisfy the heuristic: one round only
    assert sum(1 for c in output["claims"] if c["verified"]) == 2
    assert len(llm.calls) == 2
    synthesize_schema, synthesize_model = llm.calls[0]
    assert synthesize_schema is ResearchOutput
    assert synthesize_model == "strong-model"
    coverage_schema, coverage_model = llm.calls[1]
    assert coverage_schema is None
    assert coverage_model == "flash-model"


def test_research_loop_runs_second_round_and_appends_gaps(monkeypatch):
    payload = {
        "facts": [{"claim": "adoption grew", "source": "BBC"}],
        "summary": "summary",
        "claims": [
            {
                "claim": "adoption grew double-digit",
                "evidence": [{"url": "https://www.bbc.com/b", "excerpt": "y"}],
            }
        ],
    }
    llm = StubLLM(payload)
    agent = _runnable(llm, monkeypatch)

    output = agent.real(CONFIG, _planner_context())

    # one verified claim < 2 -> coverage insufficient -> a second round runs
    assert output["claims"][0]["verified"] is True
    assert len(llm.calls) == 4
    assert [schema for schema, _ in llm.calls] == [
        ResearchOutput, None, ResearchOutput, None,
    ]
    assert [model for _, model in llm.calls] == [
        "strong-model", "flash-model", "strong-model", "flash-model",
    ]


def test_research_requires_llm_in_real_mode():
    with pytest.raises(AssertionError, match="no LLM client"):
        ResearchAgent().real(CONFIG, _planner_context())


# --- quality gate ------------------------------------------------------------


def test_quality_mock_educational_approves_with_eleven_dimensions():
    out = validate_output("quality", QualityAgent().mock({"style": "educational"}, {}))
    assert out["decision"] == "approve"
    assert out["approved"] is True
    assert len(out["dimensions"]) == 11
    assert all(0 <= d["score"] <= 100 for d in out["dimensions"])


def test_quality_decide_thresholds(monkeypatch):
    monkeypatch.setattr(
        "app.config.get_settings",
        lambda: _settings(quality_revise_threshold=80),
    )
    agent = QualityAgent()
    assert agent._decide(85) == ("approve", True)
    assert agent._decide(80) == ("revise", False)
    assert agent._decide(79) == ("regenerate", False)


# --- versioning and model routing --------------------------------------------


def test_agent_prompt_version_and_model_tier_lineage():
    assert get_agent("trend").prompt_version == "1.0"
    assert get_agent("planner").prompt_version == "1.0"
    assert get_agent("research").prompt_version == "2.0"
    assert get_agent("quality").prompt_version == "2.1"
    assert get_agent("research").model_tier == "strong"
    assert get_agent("script").model_tier == "strong"
    assert get_agent("quality").model_tier == "strong"
    assert get_agent("planner").model_tier == "default"


def test_model_routing_resolves_tiers():
    from app.pipeline.llm import LLM

    llm = LLM(api_key="k", model="flash", strong_model="pro")
    assert llm.model_for("default") == "flash"
    assert llm.model_for("strong") == "pro"
    assert LLM(api_key="k", model="m").model_for("strong") == "m"


def _wait_for_terminal(
    client, run_id: str, timeout: float = 10.0, headers: dict | None = None
) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        detail = client.get(f"/runs/{run_id}", headers=headers or {}).json()
        if detail.get("status") in ("completed", "failed", "cancelled"):
            return detail
        time.sleep(0.05)
    raise AssertionError(f"run {run_id} did not reach a terminal state in time")


def test_run_records_prompt_version_per_agent(client, auth_headers):
    project = make_project(client, auth_headers)
    run = client.post(f"/projects/{project['id']}/runs", headers=auth_headers).json()
    detail = _wait_for_terminal(client, run["id"], headers=auth_headers)

    assert detail["status"] == "completed"
    by_agent = {r["agent"]: r for r in detail["results"]}
    for name in by_agent:
        assert by_agent[name]["prompt_version"] == get_agent(name).prompt_version
        assert by_agent[name]["model"] is None  # mock mode records no model
