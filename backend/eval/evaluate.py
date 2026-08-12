"""Offline evaluation harness for CreatorOS agents.

Runs the pipeline over the topics in ``dataset.jsonl`` (mock mode by
default; real mode with ``--real``) and scores the produced artifacts:

    research   — contract validity, claim count, verified-claim ratio,
                 evidence quality (mean source quality)
    quality    — the agent's own production-gate score and decision
    overall    — mean per-topic quality score (tracked across prompt
                 versions: bump an agent's ``prompt_version`` and compare)

Usage (from ``backend/``):

    .venv/Scripts/python -m eval.evaluate          # mock mode, all topics
    .venv/Scripts/python -m eval.evaluate --real   # live Gemini + tools
    .venv/Scripts/python -m eval.evaluate --limit 3

JSON report is printed to stdout; use ``--json out.json`` to persist it.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings
from app.pipeline.base import validate_output
from app.pipeline.registry import AGENT_ORDER, get_agent

DATASET = Path(__file__).with_name("dataset.jsonl")


def load_topics(path: Path) -> list[dict[str, Any]]:
    topics = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return topics


def run_topic(topic: dict[str, Any], *, real: bool) -> dict[str, Any]:
    config = {
        "name": f"Eval {topic['id']}",
        "niche": topic["niche"],
        "length_minutes": topic["length_minutes"],
        "style": topic["style"],
        "audience": topic["audience"],
        "language": "English",
        "upload_time": "18:00",
    }
    settings = get_settings()
    llm = None
    if real:
        from app.pipeline.llm import LLM

        llm = LLM(settings.gemini_api_key, settings.gemini_model, settings.gemini_model_strong)

    context: dict[str, Any] = {}
    results: dict[str, Any] = {}
    for name in AGENT_ORDER:
        agent = get_agent(name)
        agent.llm = llm
        try:
            output = agent.real(config, context) if real else agent.mock(config, context)
            output = validate_output(name, output)
        except Exception as exc:  # noqa: BLE001 - report the failure per agent
            results[name] = {"status": "failed", "error": str(exc)}
            break
        context[name] = output
        results[name] = {"status": "completed", "output": output}
    return results


def score_topic(topic: dict[str, Any], results: dict[str, Any]) -> dict[str, Any]:
    research = results.get("research", {}).get("output", {})
    quality = results.get("quality", {}).get("output", {})
    claims = research.get("claims", [])
    evidence = [ev for c in claims for ev in c.get("evidence", [])]
    evidence_quality = 0.0
    if evidence:
        from app.pipeline.evidence import source_quality

        evidence_quality = sum(
            ev.get("quality") or source_quality(ev.get("url", ""), ev.get("published_at"))
            for ev in evidence
        ) / len(evidence)
    return {
        "id": topic["id"],
        "niche": topic["niche"],
        "pipeline": (
            "completed"
            if results.get("upload", {}).get("status") == "completed"
            else "blocked"
        ),
        "research": {
            "claims": len(claims),
            "verified_claims": sum(1 for c in claims if c.get("verified")),
            "verified_ratio": round(
                sum(1 for c in claims if c.get("verified")) / len(claims), 2
            )
            if claims
            else 0.0,
            "evidence_items": len(evidence),
            "evidence_quality": round(evidence_quality, 2),
        },
        "quality": {
            "score": quality.get("score"),
            "decision": quality.get("decision"),
            "approved": quality.get("approved"),
        },
        "agents_failed": [k for k, v in results.items() if v.get("status") == "failed"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="CreatorOS evaluation harness")
    parser.add_argument("--real", action="store_true", help="run live Gemini + tools")
    parser.add_argument("--limit", type=int, default=0, help="evaluate only the first N topics")
    parser.add_argument("--json", type=Path, help="write the report JSON to a file")
    args = parser.parse_args()

    topics = load_topics(DATASET)
    if args.limit:
        topics = topics[: args.limit]

    report: dict[str, Any] = {
        "mode": "real" if args.real else "mock",
        "prompt_versions": {
            name: get_agent(name).prompt_version for name in AGENT_ORDER
        },
        "topics": [],
    }
    quality_scores: list[int] = []
    for topic in topics:
        results = run_topic(topic, real=args.real)
        scored = score_topic(topic, results)
        report["topics"].append(scored)
        if scored["quality"].get("score") is not None:
            quality_scores.append(scored["quality"]["score"])

    report["summary"] = {
        "topics_evaluated": len(report["topics"]),
        "pipelines_completed": sum(1 for t in report["topics"] if t["pipeline"] == "completed"),
        "mean_quality_score": (
            round(sum(quality_scores) / len(quality_scores), 1) if quality_scores else None
        ),
        "mean_verified_ratio": round(
            sum(t["research"]["verified_ratio"] for t in report["topics"]) / len(report["topics"]),
            2,
        )
        if report["topics"]
        else None,
    }

    if args.json:
        args.json.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
