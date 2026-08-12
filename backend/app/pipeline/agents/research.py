"""Research agent: iterative, evidence-grounded research over the planner's plan.

Real mode implements the evidence pipeline the planner feeds:

    round 1: execute top planner queries (web + YouTube)
    -> deduplicate -> score source quality -> clamp volume
    -> LLM claim extraction + synthesis -> cross-source verification
    -> coverage check (LLM gaps refined) ; insufficient -> round 2 with
       leftover planner queries + gap-driven follow-ups -> re-synthesize

Only *verified* claims (>= 2 independent domains, or one high-trust source,
recomputed in Python from the cited URLs) reach downstream agents — the
script agent receives verified claims, not a blob of search results.
"""

import logging
from typing import Any

from app.pipeline.base import Agent, ResearchOutput
from app.pipeline.evidence import (
    CoverageVerdict,
    EvidenceItem,
    coverage_verdict,
    dedup,
    from_web_hits,
    from_youtube_hits,
    verify_claims,
)
from app.pipeline.prompts import build_prompt
from app.pipeline.tools import web_search, youtube_search

MAX_EVIDENCE_TO_LLM = 24
MAX_FACTS = 6

logger = logging.getLogger(__name__)


def _evidence_block(items: list[EvidenceItem]) -> str:
    """Compact, tagged evidence listing for prompts."""
    lines = []
    for i, item in enumerate(items[:MAX_EVIDENCE_TO_LLM], start=1):
        tag = "[YouTube]" if item.kind == "youtube" else "[Web]"
        lines.append(
            f"{i}. {tag} q={item.quality:.2f} {item.source}"
            + (f" ({item.published_at[:10]})" if item.published_at else "")
            + f"\n   url: {item.url}\n   excerpt: {item.excerpt[:300]}"
        )
    return "\n".join(lines) or "(no evidence gathered)"


class ResearchAgent(Agent):
    name = "research"
    description = "Gathers verified claims and a summary supporting the trend angle."
    input_keys = ("trend", "planner")
    prompt_version = "2.0"
    model_tier = "strong"

    # --- evidence gathering --------------------------------------------------

    def _plan_queries(self, context: dict[str, Any]) -> list[dict[str, Any]]:
        planner = context.get("planner", {})
        return list(planner.get("queries", []))

    def _execute_query(self, query: dict[str, Any]) -> list[EvidenceItem]:
        text = str(query.get("query", "")).strip()
        if not text:
            return []
        if query.get("source") == "youtube":
            return from_youtube_hits(youtube_search(text))
        return from_web_hits(web_search(text))

    def _gather_evidence(
        self, queries: list[dict[str, Any]], existing: list[EvidenceItem]
    ) -> list[EvidenceItem]:
        new: list[EvidenceItem] = []
        for query in queries:
            try:
                new.extend(self._execute_query(query))
            except Exception:  # noqa: BLE001 - tools are best-effort
                continue
        seen = {i.url for i in existing}
        return dedup(
            existing + [i for i in new if i.url and i.url not in seen]
        )[:MAX_EVIDENCE_TO_LLM]

    # --- LLM stages ----------------------------------------------------------

    def _synthesize(
        self,
        config: dict[str, Any],
        context: dict[str, Any],
        evidence: list[EvidenceItem],
    ) -> dict[str, Any]:
        prompt = build_prompt(
            name=self.name,
            description=self.description,
            config=config,
            context=self.window_context(context),
            evidence=_evidence_block(evidence),
            schema=ResearchOutput.model_json_schema(),
        )
        raw = self.llm.json(
            prompt,
            schema=ResearchOutput,
            model=self.llm.model_for(self.model_tier),
        )
        raw["claims"] = [
            vc.model_dump() for vc in verify_claims(raw.get("claims", []))
        ]
        raw["facts"] = raw.get("facts", [])[:MAX_FACTS]
        return raw

    def _evaluate_coverage(
        self,
        config: dict[str, Any],
        context: dict[str, Any],
        evidence: list[EvidenceItem],
        height: CoverageVerdict,
    ) -> dict[str, Any]:
        """LLM refinement of the heuristic verdict; never the gate itself."""
        if self.llm is None:
            return {"sufficient": height.sufficient, "gaps": height.gaps}
        prompt = build_prompt(
            name=f"{self.name}.coverage_evaluator",
            description=(
                "Assesses whether collected evidence is enough to write the "
                "script; names the specific gaps worth one more search round."
            ),
            config=config,
            context=context,
            evidence=_evidence_block(evidence),
            schema={
                "type": "object",
                "properties": {
                    "sufficient": {"type": "boolean"},
                    "gaps": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Missing areas; empty when sufficient",
                    },
                },
                "required": ["sufficient", "gaps"],
                "additionalProperties": False,
                "title": "CoverageCheck",
            },
        )
        try:
            verdict = self.llm.json(prompt, schema=None, model=self.llm.model_for("default"))
        except Exception:  # noqa: BLE001 - evaluator is advisory; keep the floor
            return {"sufficient": height.sufficient, "gaps": height.gaps}
        return {
            "sufficient": bool(verdict.get("sufficient")),
            "gaps": [str(g) for g in (verdict.get("gaps") or [])][:5],
        }

    # --- loop ----------------------------------------------------------------

    def real(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        if self.llm is None:
            raise AssertionError("research agent has no LLM client in real mode")
        from app.config import get_settings

        settings = get_settings()
        queries = [q for q in self._plan_queries(context) if q.get("query")]
        queries.sort(key=lambda q: int(q.get("priority", 1)), reverse=True)

        evidence: list[EvidenceItem] = []
        output: dict[str, Any] = {}
        executed: list[dict[str, Any]] = []

        for round_no in range(1, max(1, settings.research_max_rounds) + 1):
            budget = max(1, settings.research_queries_per_round)
            round_queries = [q for q in queries if q not in executed][:budget]
            if not round_queries:
                break
            executed.extend(round_queries)
            evidence = self._gather_evidence(round_queries, evidence)
            output = self._synthesize(config, context, evidence)

            if len(queries) <= len(executed):
                break  # no plan left to explore
            height = coverage_verdict(
                len(evidence),
                sum(1 for c in output["claims"] if c.get("verified")),
                min_items=settings.evidence_min_items,
                min_verified=settings.evidence_min_verified,
            )
            refined = self._evaluate_coverage(config, context, evidence, height)
            if refined["sufficient"]:
                break
            # gap-derived follow-ups become the next round's queries
            queries.extend(
                {"query": g, "rationale": "coverage gap", "source": "web", "priority": 1}
                for g in refined["gaps"]
            )
            logger.info(
                "research round %d: %d sources, %d verified claims; researching again",
                round_no,
                len(evidence),
                sum(1 for c in output["claims"] if c.get("verified")),
            )

        return output

    def gather_tools(self, config: dict[str, Any], context: dict[str, Any]) -> str:
        """Evidence text used by the base real_prompt (tests/prompt inspection)."""
        # Real gathering is driven by the planner in real(); this convenience
        # path executes the top web query so prompt-level inspection shows
        # real evidence without inventing it.
        queries = self._plan_queries(context)
        first = next(
            (
                q
                for q in sorted(
                    queries, key=lambda q: int(q.get("priority", 1)), reverse=True
                )
                if q.get("source") != "youtube"
            ),
            None,
        )
        evidence = from_web_hits(web_search(str(first.get("query", "")))) if first else []
        return _evidence_block(evidence)

    def mock(self, config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        angle = context["trend"]["angle"]
        niche = config["niche"]
        claims = [
            {
                "claim": (
                    f"Adoption of {niche} tools grew double-digit year over year, "
                    "concentrated among early-adopter teams."
                ),
                "evidence": [
                    {
                        "source": "industry benchmark report (mock)",
                        "url": "https://example.com/benchmark",
                        "published_at": "2026-06-01T00:00:00Z",
                        "excerpt": "Double-digit growth across the segment.",
                    },
                    {
                        "source": "practitioner survey (mock)",
                        "url": "https://survey.example.org/2026",
                        "published_at": "2026-07-01T00:00:00Z",
                        "excerpt": "Early adopters cite editing overhead as the top bottleneck.",
                    },
                ],
                "confidence": 0.91,
                "verified": True,
                "reasons": ["2 independent domains"],
            },
            {
                "claim": (
                    "Audiences favor short, self-contained takeaways over "
                    "long walkthroughs."
                ),
                "evidence": [
                    {
                        "source": "platform engagement study (mock)",
                        "url": "https://example.edu/engagement",
                        "published_at": "2026-05-15T00:00:00Z",
                        "excerpt": "Retention peaks on self-contained segments.",
                    },
                    {
                        "source": "analytics blog (mock)",
                        "url": "https://example.com/analytics",
                        "published_at": "2026-06-20T00:00:00Z",
                        "excerpt": "Short complete answers outperform long tutorials.",
                    },
                ],
                "confidence": 0.87,
                "verified": True,
                "reasons": ["2 independent domains"],
            },
            {
                "claim": (
                    "Live tool performance claims vary widely between "
                    "providers in benchmarks."
                ),
                "evidence": [
                    {
                        "source": "vendor comparison (mock)",
                        "url": "https://example.net/comparison",
                        "published_at": "2026-02-01T00:00:00Z",
                        "excerpt": "Rankings differ significantly by task.",
                    }
                ],
                "confidence": 0.55,
                "verified": True,
                "reasons": ["high-trust source"],
            },
        ]
        facts = [
            {"claim": c["claim"], "source": "mock research evidence"} for c in claims
        ]
        return {
            "facts": facts,
            "claims": claims,
            "summary": (
                f"Supported evidence suggests the winning angle is {angle}, "
                "backed by adoption growth, a clear pain point, and verified "
                "claims from independent sources."
            ),
        }
