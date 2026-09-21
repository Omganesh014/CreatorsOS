from app.config import Settings
from app.pipeline.agents.footage import FootageAgent
from app.pipeline.agents.render import _subtitles_arg
from app.pipeline.rendering import generate_ambient_music


def test_settings_orientation_and_dimensions():
    # Landscape
    s_land = Settings(video_orientation="landscape", render_width=1280, render_height=720)
    assert not s_land.is_portrait
    assert s_land.effective_render_dimensions == (1280, 720)

    # Portrait (9:16)
    s_port = Settings(video_orientation="portrait", render_width=1280, render_height=720)
    assert s_port.is_portrait
    assert s_port.effective_render_dimensions == (720, 1280)


def test_subtitles_arg_styling():
    # Default without settings
    assert _subtitles_arg(None) == "subtitles=captions.srt"

    # With custom styling settings
    s = Settings(
        caption_font_size=28,
        caption_font_color="&H00FFFF00",
        caption_outline_color="&H00000000",
        caption_outline_width=3,
        caption_alignment=2,
    )
    arg = _subtitles_arg(s)
    assert "FontSize=28" in arg
    assert "PrimaryColour=&H00FFFF00" in arg
    assert "Outline=3" in arg


def test_generate_ambient_music(tmp_path):
    out_file = tmp_path / "ambient.wav"
    result = generate_ambient_music(duration_s=2.5, out_path=out_file)
    assert result.exists()
    assert result.stat().st_size > 1000  # valid wav with audio samples


def test_footage_agent_orientation_query(monkeypatch):
    captured_params = {}

    class MockResp:
        status_code = 200
        def json(self):
            return {"videos": []}

    class MockClient:
        def __init__(self, *args, **kwargs):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def get(self, url, params=None, headers=None):
            captured_params.update(params)
            return MockResp()

    monkeypatch.setattr("httpx.Client", MockClient)
    monkeypatch.setattr("app.pipeline.agents.footage.get_settings", lambda: Settings(
        video_orientation="portrait",
        pexels_api_key="px-test",
    ))

    agent = FootageAgent()
    agent.run_id = "test-run"
    context = {
        "video": {
            "scenes": [
                {
                    "index": 0,
                    "description": "city lights",
                    "visuals": ["city skyline"],
                    "duration_s": 3,
                }
            ]
        }
    }
    agent.real({}, context)
    assert captured_params.get("orientation") == "portrait"
