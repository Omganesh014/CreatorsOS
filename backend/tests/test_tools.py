"""External tools: parsing, provider dispatch, and best-effort degradation."""

import httpx
import pytest

from app.pipeline.agents import research, trend
from app.pipeline.tools import web_search, youtube_search, youtube_trending


def _mock_client(responses: list[dict]) -> object:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=responses.pop(0))

    return httpx.Client(transport=httpx.MockTransport(handler))


_HIT_PAYLOAD = {
    "items": [{"id": {"videoId": "v1"}, "snippet": {"title": "t", "channelTitle": "c"}}]
}


def test_youtube_search_parses_snippet(monkeypatch, settings_factory):
    payload = {
        "items": [
            {
                "id": {"videoId": "abc123"},
                "snippet": {
                    "title": "A video",
                    "channelTitle": "A Channel",
                    "publishedAt": "2026-01-01T00:00:00Z",
                },
            },
            {"id": {"videoId": None}, "snippet": {"title": "no id"}},
        ]
    }
    monkeypatch.setattr("app.pipeline.tools._client", lambda: _mock_client([payload]))
    monkeypatch.setattr(
        "app.pipeline.tools.get_settings", lambda: settings_factory(youtube_api_key="k")
    )

    videos = youtube_search("AI tools")
    assert len(videos) == 1
    assert videos[0]["title"] == "A video"
    assert videos[0]["channel"] == "A Channel"
    assert videos[0]["video_id"] == "abc123"


def test_youtube_search_missing_key_returns_empty(monkeypatch, settings_factory):
    # hermetic: force a keyless settings so a real key in .env cannot leak
    monkeypatch.setattr(
        "app.pipeline.tools.get_settings",
        lambda: settings_factory(youtube_api_key=""),
    )
    assert youtube_search("anything") == []


def test_youtube_trending_parses_statistics(monkeypatch, settings_factory):
    payload = {
        "items": [
            {
                "id": "vid1",
                "snippet": {"title": "Top", "channelTitle": "C"},
                "statistics": {"viewCount": "12345"},
            }
        ]
    }
    monkeypatch.setattr("app.pipeline.tools._client", lambda: _mock_client([payload]))
    monkeypatch.setattr(
        "app.pipeline.tools.get_settings", lambda: settings_factory(youtube_api_key="k")
    )

    videos = youtube_trending("US")
    assert videos[0]["view_count"] == 12345


def test_cached_tool_result_skips_network(monkeypatch, settings_factory):
    cached = [{"video_id": "cached"}]
    monkeypatch.setattr("app.pipeline.tools.tool_cache_get", lambda *a, **k: cached)
    monkeypatch.setattr(
        "app.pipeline.tools.get_settings",
        lambda: settings_factory(
            youtube_api_key="k", web_search_provider="tavily", web_search_api_key="t"
        ),
    )

    def _network(*args: object) -> object:
        raise AssertionError("network call should be skipped on cache hit")

    monkeypatch.setattr("app.pipeline.tools._client", _network)

    assert youtube_search("q") == cached
    assert youtube_trending("US") == cached
    assert web_search("q") == cached


def test_tool_result_persisted_to_cache(monkeypatch, settings_factory):
    writes: list[tuple] = []

    def fake_write(tool: str, params: dict, results: list) -> None:
        writes.append((tool, params, results))

    monkeypatch.setattr("app.pipeline.tools.tool_cache_get", lambda *a, **k: None)
    monkeypatch.setattr("app.pipeline.tools.tool_cache_set", fake_write)
    payload = {
        "items": [{"id": {"videoId": "abc"}, "snippet": {"title": "t", "channelTitle": "c"}}]
    }
    monkeypatch.setattr("app.pipeline.tools._client", lambda: _mock_client([payload]))
    monkeypatch.setattr(
        "app.pipeline.tools.get_settings", lambda: settings_factory(youtube_api_key="k")
    )

    youtube_search("AI tools")
    assert writes and writes[0][0] == "youtube_search"
    assert writes[0][2][0]["video_id"] == "abc"


def test_web_search_tavily(monkeypatch, settings_factory):
    payload = {
        "results": [
            {"title": "R", "url": "https://example.com", "content": "snip"}
        ]
    }
    monkeypatch.setattr("app.pipeline.tools._client", lambda: _mock_client([payload]))
    monkeypatch.setattr(
        "app.pipeline.tools.get_settings",
        lambda: settings_factory(web_search_provider="tavily", web_search_api_key="t"),
    )
    hits = web_search("query")
    assert hits == [{"title": "R", "url": "https://example.com", "snippet": "snip"}]


def test_web_search_unconfigured_returns_empty(monkeypatch, settings_factory):
    # hermetic: force an unconfigured provider so a real key in .env cannot leak
    monkeypatch.setattr(
        "app.pipeline.tools.get_settings",
        lambda: settings_factory(web_search_provider="none", web_search_api_key=""),
    )
    assert web_search("query") == []


def _counting_client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_transient_5xx_retries_and_recovers(monkeypatch, settings_factory):
    monkeypatch.setattr("app.pipeline.tools.time.sleep", lambda _: None)
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(502, text="upstream hiccup")
        payload = _HIT_PAYLOAD
        return httpx.Response(200, json=payload)

    monkeypatch.setattr("app.pipeline.tools._client", lambda: _counting_client(handler))
    monkeypatch.setattr(
        "app.pipeline.tools.get_settings", lambda: settings_factory(youtube_api_key="k")
    )
    assert youtube_search("q")[0]["video_id"] == "v1"
    assert calls["n"] == 2


def test_persistent_5xx_returns_empty(monkeypatch, settings_factory):
    monkeypatch.setattr("app.pipeline.tools.time.sleep", lambda _: None)
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(503, text="still down")

    monkeypatch.setattr("app.pipeline.tools._client", lambda: _counting_client(handler))
    monkeypatch.setattr(
        "app.pipeline.tools.get_settings", lambda: settings_factory(youtube_api_key="k")
    )
    assert youtube_search("q") == []
    assert calls["n"] == 3  # MAX_RETRIES


def test_quota_response_not_retried(monkeypatch, settings_factory):
    monkeypatch.setattr("app.pipeline.tools.time.sleep", lambda _: None)
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(
            403,
            json={"error": {"errors": [{"reason": "quotaExceeded"}]}},
        )

    monkeypatch.setattr("app.pipeline.tools._client", lambda: _counting_client(handler))
    monkeypatch.setattr(
        "app.pipeline.tools.get_settings", lambda: settings_factory(youtube_api_key="k")
    )
    assert youtube_search("q") == []
    assert calls["n"] == 1  # quota is not transient — no retries


def test_client_4xx_not_retried(monkeypatch, settings_factory):
    monkeypatch.setattr("app.pipeline.tools.time.sleep", lambda _: None)
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(401, text="invalid key")

    monkeypatch.setattr("app.pipeline.tools._client", lambda: _counting_client(handler))
    monkeypatch.setattr(
        "app.pipeline.tools.get_settings", lambda: settings_factory(youtube_api_key="k")
    )
    assert youtube_search("q") == []
    assert calls["n"] == 1


def test_429_retry_after_recovers(monkeypatch, settings_factory):
    sleeps: list[float] = []
    monkeypatch.setattr("app.pipeline.tools.time.sleep", lambda s: sleeps.append(s))
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "2"}, text="rate limited")
        payload = _HIT_PAYLOAD
        return httpx.Response(200, json=payload)

    monkeypatch.setattr("app.pipeline.tools._client", lambda: _counting_client(handler))
    monkeypatch.setattr(
        "app.pipeline.tools.get_settings", lambda: settings_factory(youtube_api_key="k")
    )
    assert youtube_search("q")[0]["video_id"] == "v1"
    assert calls["n"] == 2
    assert sleeps == [2.0]  # honored Retry-After, capped at MAX_BACKOFF_S


def test_trend_gather_tools_includes_trending(monkeypatch, settings_factory):
    monkeypatch.setattr(
        "app.pipeline.agents.trend.youtube_trending",
        lambda *a, **k: [{"title": "T", "channel": "C", "view_count": 5}],
    )
    monkeypatch.setattr(
        "app.pipeline.agents.trend.youtube_search", lambda *a, **k: []
    )
    text = trend.TrendAgent().gather_tools({"niche": "AI"}, {})
    assert "Most popular videos" in text
    assert "T (channel: C" in text


def test_trend_gather_tools_empty_when_no_tools(monkeypatch, settings_factory):
    monkeypatch.setattr(
        "app.pipeline.tools.get_settings", lambda: settings_factory(youtube_api_key="")
    )
    assert trend.TrendAgent().gather_tools({"niche": "AI"}, {}) == ""


def test_research_gather_tools_cites_sources(monkeypatch, settings_factory):
    monkeypatch.setattr(
        "app.pipeline.agents.research.web_search",
        lambda *a, **k: [{"title": "Doc", "url": "https://example.com", "snippet": "x"}],
    )
    text = research.ResearchAgent().gather_tools(
        {"niche": "AI"},
        {
            "trend": {"angle": "angular"},
            "planner": {
                "queries": [
                    {
                        "query": "angular trend stats",
                        "rationale": "primary",
                        "source": "web",
                        "priority": 1,
                    }
                ]
            },
        },
    )
    assert "https://example.com" in text
    assert text != "(no evidence gathered)"


def test_real_prompt_embeds_tool_findings(monkeypatch):
    monkeypatch.setattr(
        "app.pipeline.agents.trend.youtube_search", lambda *a, **k: []
    )
    monkeypatch.setattr(
        "app.pipeline.agents.trend.youtube_trending",
        lambda *a, **k: [{"title": "Hot", "channel": "C", "view_count": 1}],
    )
    prompt = trend.TrendAgent().real_prompt({"niche": "AI"}, {})
    assert "ground truth from tools" in prompt
    assert "Hot" in prompt


@pytest.fixture()
def settings_factory():
    from app.config import Settings

    def factory(**overrides) -> Settings:
        base = Settings(_env_file=None)
        for key, value in overrides.items():
            setattr(base, key, value)
        return base

    return factory
