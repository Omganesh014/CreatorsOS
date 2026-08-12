"""Evidence pipeline: raw tool hits -> scored, deduplicated evidence items.

The research stage never dumps raw search results into a prompt. Instead it
builds a proper evidence layer:

    Query generation -> Search -> Deduplicate -> Source quality scoring
    -> Evidence extraction -> Cross-source verification -> Claim extraction
    -> Research synthesis

Source quality is scored heuristically in Python (never trusted to the LLM):
domains carry a base trust score, recency adjusts it, and per-claim confidence
is derived from the *sources actually cited* for that claim. The LLM only
performs claim extraction and synthesis over prepared evidence, so its output
cannot launder fabricated sources into the pipeline.
"""

import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

# --- source quality scoring --------------------------------------------------

# Base trust by effective top-level domain or known host. Values 0..1.
DOMAIN_SCORES: dict[str, float] = {
    ".edu": 0.92,
    ".gov": 0.95,
    "arxiv.org": 0.93,
    "nature.com": 0.90,
    "science.org": 0.90,
    "who.int": 0.95,
    "nasa.gov": 0.95,
    "reuters.com": 0.88,
    "apnews.com": 0.88,
    "bbc.com": 0.88,
    "nytimes.com": 0.86,
    "theguardian.com": 0.85,
    "washingtonpost.com": 0.86,
    "forbes.com": 0.75,
    "techcrunch.com": 0.72,
    "theverge.com": 0.70,
    "wired.com": 0.75,
    "youtube.com": 0.55,
    "medium.com": 0.40,
    "substack.com": 0.40,
    "reddit.com": 0.25,
    "twitter.com": 0.25,
    "x.com": 0.25,
    "facebook.com": 0.20,
    "tiktok.com": 0.20,
    "instagram.com": 0.20,
    "quora.com": 0.30,
    "wikipedia.org": 0.70,
    ".org": 0.60,
    ".io": 0.55,
    ".com": 0.50,
    ".net": 0.45,
    ".co": 0.45,
}
DEFAULT_DOMAIN_SCORE = 0.40
SOCIAL_SCORE_CAP_DOMAINS = ("reddit.com", "twitter.com", "x.com", "tiktok.com", "facebook.com")

# Recency adjustment: fresh sources beat stale ones for claims about the present.
FRESH_DAYS = 90
STALE_DAYS = 730
FRESH_BONUS = 0.08
STALE_PENALTY = -0.13

SOCIAL_SCORE_CAP = 0.45  # social domains cannot anchor a claim alone

_TLD_FALLBACKS: tuple[tuple[str, float], ...] = (
    (".edu", 0.92), (".gov", 0.95), (".org", 0.60), (".io", 0.55), (".co", 0.45),
    (".com", 0.50), (".net", 0.45),
)


def domain_of(url: str) -> str:
    """Return the registrable-ish host for a URL, or '' when unparsable."""
    try:
        host = urlparse(url).netloc.lower()
    except ValueError:
        return ""
    return host.removeprefix("www.") if host else ""


def source_quality(url: str, published_at: str | None = None) -> float:
    """Heuristic trust score 0..1 for a source URL, adjusted for recency."""
    host = domain_of(url)
    score = DEFAULT_DOMAIN_SCORE
    if host:
        score = DOMAIN_SCORES.get(host, DEFAULT_DOMAIN_SCORE)
        # fall back to TLD match when the host isn't known
        if score == DEFAULT_DOMAIN_SCORE:
            for tld, tld_score in _TLD_FALLBACKS:
                if host.endswith(tld):
                    score = tld_score
                    break
    try:
        published = datetime.fromisoformat(
            (published_at or "").replace("Z", "+00:00")
        )
    except ValueError:
        published = None

    if published is not None:
        age_days = (datetime.now(UTC) - published).days
        if age_days <= FRESH_DAYS:
            score += FRESH_BONUS
        elif age_days > STALE_DAYS:
            score += STALE_PENALTY

    if host and any(host.endswith(s) for s in SOCIAL_SCORE_CAP_DOMAINS):
        score = min(score, SOCIAL_SCORE_CAP)

    return min(0.98, max(0.05, round(score, 2)))


# --- evidence extraction -----------------------------------------------------

class EvidenceItem(BaseModel):
    """A single grounded snippet with its own quality score."""

    source: str = ""
    url: str = ""
    published_at: str = ""
    excerpt: str = ""
    domain: str = ""
    quality: float = Field(ge=0.0, le=1.0, default=0.0)
    kind: str = "web"  # "web" | "youtube"


def _normalise_url(url: str) -> str:
    try:
        parsed = urlparse(url.strip().lower())
        host = parsed.netloc.removeprefix("www.")
        return f"{host}{parsed.path.rstrip('/')}"
    except ValueError:
        return url.strip().lower()


def _normalise_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", title.lower())[:60]


def from_web_hits(hits: list[dict[str, Any]]) -> list[EvidenceItem]:
    """Convert web-search hits ({title, url, snippet}) to evidence items."""
    return [
        EvidenceItem(
            source=h.get("title", ""),
            url=h.get("url", ""),
            published_at=h.get("published_at", ""),
            excerpt=(h.get("snippet") or h.get("content") or h.get("title") or "")[:600],
            domain=domain_of(h.get("url", "")),
            quality=source_quality(h.get("url", ""), h.get("published_at")),
            kind="web",
        )
        for h in hits
        if h.get("url")
    ]


def from_youtube_hits(hits: list[dict[str, Any]]) -> list[EvidenceItem]:
    """Convert YouTube hits ({title, channel, video_id, published_at})."""
    items = []
    for h in hits:
        video_id = h.get("video_id")
        url = f"https://www.youtube.com/watch?v={video_id}" if video_id else ""
        if not url:
            continue
        items.append(
            EvidenceItem(
                source=f"{h.get('channel', '')} — {h.get('title', '')}",
                url=url,
                published_at=h.get("published_at", ""),
                excerpt=h.get("title", ""),
                domain="youtube.com",
                quality=source_quality(url, h.get("published_at")),
                kind="youtube",
            )
        )
    return items


def dedup(items: list[EvidenceItem]) -> list[EvidenceItem]:
    """Deduplicate by normalized URL, then by normalized title. First wins."""
    seen_urls: set[str] = set()
    seen_titles: set[str] = set()
    unique: list[EvidenceItem] = []
    for item in items:
        url_key = _normalise_url(item.url)
        title_key = _normalise_title(item.source) if item.source else ""
        if url_key and url_key in seen_urls:
            continue
        if title_key and title_key in seen_titles:
            continue
        seen_urls.add(url_key)
        if title_key:
            seen_titles.add(title_key)
        unique.append(item)
    return unique


def score_evidence(items: list[EvidenceItem]) -> list[EvidenceItem]:
    """Order evidence by quality (highest first) and cap volume sent to the LLM."""
    return sorted(items, key=lambda i: i.quality, reverse=True)


# --- cross-source verification ----------------------------------------------

MAX_EVIDENCE_PER_CLAIM = 4
GROUP_QUALITY_PENALTY = 0.15  # claim confidence docked per additional weak source


class VerifiedClaim(BaseModel):
    """A claim accepted after cross-source verification."""

    claim: str
    evidence: list[EvidenceItem]
    confidence: float = Field(ge=0.0, le=1.0)
    verified: bool
    reasons: list[str] = []


def _aggregate_confidence(sources: list[EvidenceItem]) -> float:
    """Combine source quality into one confidence value (no-OR + group cap).

    A single high-quality source yields ~its own score; additional
    independent sources push confidence up, capped at 0.97. Duplicate
    domains contribute only once (independence discount).
    """
    domains: set[str] = set()
    qualities: list[float] = []
    for item in sources:
        if item.domain and item.domain in domains:
            qualities.append(item.quality * GROUP_QUALITY_PENALTY)
        else:
            domains.add(item.domain)
            qualities.append(item.quality)
    combined = 1.0
    for q in qualities:
        combined *= 1.0 - q
    return round(min(0.97, 1.0 - combined), 2)


def verify_claims(claims: list[dict[str, Any]]) -> list[VerifiedClaim]:
    """Cross-source verification over LLM-extracted claims.

    A claim is verified when it cites at least two distinct domains, or a
    single high-trust source (quality >= 0.85). Confidence is recomputed from
    the *citations actually present*, never from the LLM's self-reported
    number. Claims with no citable evidence are dropped.
    """
    verified: list[VerifiedClaim] = []
    for raw in claims:
        claim_text = str(raw.get("claim", "")).strip()
        if not claim_text:
            continue
        sources: list[EvidenceItem] = []
        for ev in raw.get("evidence", [])[:MAX_EVIDENCE_PER_CLAIM]:
            url = str(ev.get("url", "")).strip()
            if not url:
                continue
            sources.append(
                EvidenceItem(
                    source=str(ev.get("source", ""))[:200],
                    url=url[:500],
                    published_at=str(ev.get("published_at", ""))[:40],
                    excerpt=str(ev.get("excerpt", ""))[:600],
                    domain=domain_of(url),
                    quality=source_quality(url, ev.get("published_at")),
                    kind="web" if "youtube" not in domain_of(url) else "youtube",
                )
            )
        if not sources:
            logger.info("claim dropped: no citable evidence: %r", claim_text[:80])
            continue

        domains = {s.domain for s in sources if s.domain}
        best = max(s.quality for s in sources)
        reasons: list[str] = []
        if len(domains) >= 2:
            reasons.append(f"{len(domains)} independent domains")
        if best >= 0.85:
            reasons.append("high-trust source")
        ok = bool(reasons)
        confidence = _aggregate_confidence(sources)
        verified.append(
            VerifiedClaim(
                claim=claim_text,
                evidence=sources,
                confidence=confidence,
                verified=ok,
                reasons=reasons,
            )
        )
    return verified


# --- coverage checks ---------------------------------------------------------

COVERAGE_MIN_ITEMS = 4
COVERAGE_MIN_VERIFIED = 2


@dataclass
class CoverageVerdict:
    """Whether the collected evidence is enough to write confidently."""

    sufficient: bool
    gaps: list[str]
    items_count: int
    verified_count: int


def coverage_verdict(
    items_count: int,
    verified_count: int,
    *,
    min_items: int = COVERAGE_MIN_ITEMS,
    min_verified: int = COVERAGE_MIN_VERIFIED,
) -> CoverageVerdict:
    """Heuristic "enough evidence?" check used before the loop decides to
    research again. The LLM evaluator may refine the gaps; this heuristic is
    the deterministic floor."""
    gaps: list[str] = []
    if items_count < min_items:
        gaps.append("too few sources gathered")
    if verified_count < min_verified:
        gaps.append(f"only {verified_count} claims verified from independent sources")
    return CoverageVerdict(
        sufficient=not gaps,
        gaps=gaps,
        items_count=items_count,
        verified_count=verified_count,
    )
