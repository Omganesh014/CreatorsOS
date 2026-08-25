import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { AgentResultView } from "@/components/agent-results";
import type { AgentResult, AgentOutput, AgentName, ThumbnailOutput } from "@/lib/types";

const outputs: Record<AgentName, AgentOutput> = {
  trend: {
    trends: [{ title: "Trend A", reason: "Reason A" }],
    angle: "the hidden playbook",
    score: 84,
  },
  planner: {
    focus: "Research focus",
    queries: [
      { query: "Query one", rationale: "Rationale one", source: "web", priority: 5 },
    ],
  },
  research: {
    facts: [{ claim: "Fact claim", source: "source report" }],
    claims: [],
    summary: "Research summary",
  },
  competitor: {
    videos: [
      {
        title: "Rival video",
        channel: "Rival channel",
        strengths: ["Deep coverage"],
        weaknesses: ["Runs long"],
      },
    ],
    differentiator: "Fact-first and short",
  },
  script: {
    title: "Test video title",
    sections: [{ heading: "First section", body: "Section body text" }],
    hook: "The hook line",
    cta: "The call to action",
  },
  seo: {
    title: "SEO title",
    description: "SEO description",
    tags: ["tag1", "tag2"],
    keywords: ["kw1"],
    category: "Education",
  },
  voice: {
    lines: [{ text: "Line text", speaker: "narrator", tone: "energetic" }],
    narrator_style: "warm pacing",
  },
  video: {
    scenes: [{ description: "Scene description", duration_s: 125, visuals: ["b-roll"] }],
    total_duration_s: 125,
  },
  tts: {
    audio_url: "/media/runs/run-1/tts/narration.mp3",
    duration_s: 125,
    voice: "Rachel",
    source: "elevenlabs",
    segments: [{ index: 0, text: "Hello", start_s: 0, end_s: 2.5 }],
  },
  footage: {
    clips: [
      {
        index: 0,
        url: "/media/runs/run-1/footage/scene_00.mp4",
        source: "pexels",
        duration_s: 30,
        description: "Drone shot of a coastline",
      },
    ],
    total_duration_s: 30,
  },
  render: {
    video_url: "/media/runs/run-1/render/video.mp4",
    duration_s: 125,
    width: 1280,
    height: 720,
    captions: true,
    fps: 24,
    captions_url: "/media/runs/run-1/render/captions.srt",
  },
  thumbnail: {
    title_text: "3-6 words",
    style: "clean minimal",
    colors: ["#0ea5e9", "#ffffff"],
    composition: "Subject left",
    image_url: null,
    source: "concept",
    frame_time_s: null,
    quadrant: null,
    width: 1280,
    height: 720,
  },
  quality: {
    dimensions: [
      { name: "Accuracy", score: 92 },
      { name: "Hook", score: 88 },
    ],
    score: 90,
    decision: "approve",
    issues: ["An issue"],
    fixes: ["A fix"],
    approved: true,
    degradation: [],
  },
  upload: {
    title: "Upload title",
    description: "Upload description",
    scheduled_time: "09:00",
    visibility: "private",
    video_url: null,
  },
};

function resultFor(agent: AgentName): AgentResult {
  return {
    agent,
    status: "completed",
    contract_version: 1,
    input_tokens: 0,
    output_tokens: 0,
    cost_usd: 0,
    output: outputs[agent],
    error: null,
    created_at: "2026-01-01T00:00:00Z",
  };
}

describe("AgentResultView", () => {
  it("renders trend output readably", () => {
    render(<AgentResultView result={resultFor("trend")} />);
    expect(screen.getByText("the hidden playbook")).toBeInTheDocument();
    expect(screen.getByText("Trend A")).toBeInTheDocument();
    expect(screen.getByText("Angle score: 84/100")).toBeInTheDocument();
  });

  it("renders research output with sources", () => {
    render(<AgentResultView result={resultFor("research")} />);
    expect(screen.getByText("Research summary")).toBeInTheDocument();
    expect(screen.getByText(/source report/)).toBeInTheDocument();
  });

  it("renders competitor output with strengths and weaknesses", () => {
    render(<AgentResultView result={resultFor("competitor")} />);
    expect(screen.getByText("Fact-first and short")).toBeInTheDocument();
    expect(screen.getByText("Rival video")).toBeInTheDocument();
    expect(screen.getByText("+ Deep coverage")).toBeInTheDocument();
    expect(screen.getByText("− Runs long")).toBeInTheDocument();
  });

  it("renders the script as a readable document with download and copy actions", () => {
    render(<AgentResultView result={resultFor("script")} />);
    expect(
      screen.getByRole("heading", { name: "Test video title", level: 3 }),
    ).toBeInTheDocument();
    expect(screen.getByText("The hook line")).toBeInTheDocument();
    expect(screen.getByText("1. First section")).toBeInTheDocument();
    expect(screen.getByText("Section body text")).toBeInTheDocument();
    expect(screen.getByText("The call to action")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download .md" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Copy script" })).toBeInTheDocument();
  });

  it("renders SEO fields with copy buttons and chips", () => {
    render(<AgentResultView result={resultFor("seo")} />);
    expect(screen.getByText("SEO title")).toBeInTheDocument();
    expect(screen.getByText("SEO description")).toBeInTheDocument();
    expect(screen.getByText("tag1")).toBeInTheDocument();
    expect(screen.getByText("kw1")).toBeInTheDocument();
    expect(screen.getByText("Education")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Copy" }).length).toBe(2);
  });

  it("renders voice lines with tone", () => {
    render(<AgentResultView result={resultFor("voice")} />);
    expect(screen.getByText("Line text")).toBeInTheDocument();
    expect(screen.getByText("energetic")).toBeInTheDocument();
    expect(screen.getByText("warm pacing")).toBeInTheDocument();
  });

  it("renders video scenes with formatted duration", () => {
    render(<AgentResultView result={resultFor("video")} />);
    expect(screen.getByText(/Total duration · 2:05/)).toBeInTheDocument();
    expect(screen.getByText("1 scene planned")).toBeInTheDocument();
    expect(screen.getByText("Scene description")).toBeInTheDocument();
    expect(screen.getByText("b-roll")).toBeInTheDocument();
  });

  it("renders thumbnail palette swatches", () => {
    render(<AgentResultView result={resultFor("thumbnail")} />);
    expect(screen.getByText("3-6 words")).toBeInTheDocument();
    expect(screen.getByLabelText("Color #0ea5e9")).toBeInTheDocument();
    expect(screen.getByText("#0ea5e9 #ffffff")).toBeInTheDocument();
  });

  it("renders quality verdict with score, dimensions, and issues", () => {
    render(<AgentResultView result={resultFor("quality")} />);
    expect(screen.getByText("90 / 100")).toBeInTheDocument();
    expect(screen.getByText("92 / 100")).toBeInTheDocument();
    expect(screen.getByText("88 / 100")).toBeInTheDocument();
    expect(screen.getByText("Approved")).toBeInTheDocument();
    expect(screen.getByText("• An issue")).toBeInTheDocument();
    expect(screen.getByText("• A fix")).toBeInTheDocument();
    expect(screen.queryByTestId("quality-degradation")).not.toBeInTheDocument();
  });

  it("warns about degraded providers under the quality score", () => {
    const result = resultFor("quality");
    result.output = {
      ...outputs.quality,
      decision: "revise",
      approved: false,
      degradation: [
        {
          component: "Voice",
          provider: "synthetic-beeps",
          reason: "TTS chain degraded to synthetic beep narration.",
        },
      ],
    };
    render(<AgentResultView result={result} />);
    expect(screen.getByTestId("quality-degradation")).toBeInTheDocument();
    expect(screen.getByText("synthetic-beeps")).toBeInTheDocument();
    expect(screen.getByText(/TTS chain degraded/)).toBeInTheDocument();
    expect(screen.getByText("Needs revision")).toBeInTheDocument();
  });

  it("renders the composited thumbnail with source metadata", () => {
    const result = resultFor("thumbnail");
    result.output = {
      ...outputs.thumbnail,
      image_url: "/media/runs/run-1/thumbnail/thumbnail.png",
      source: "video-frame",
      frame_time_s: 5,
      quadrant: "tr",
    } as ThumbnailOutput;
    render(<AgentResultView result={result} />);
    const img = screen.getByTestId("thumbnail-image");
    expect(img).toHaveAttribute(
      "src",
      "http://localhost:8000/media/runs/run-1/thumbnail/thumbnail.png",
    );
    expect(screen.getByText("video-frame")).toBeInTheDocument();
    expect(screen.getByText("5s")).toBeInTheDocument();
    expect(screen.getByText("tr")).toBeInTheDocument();
  });

  it("renders TTS narration with audio player and segments", () => {
    render(<AgentResultView result={resultFor("tts")} />);
    expect(screen.getByText(/Duration · 2:05/)).toBeInTheDocument();
    expect(screen.getByText("Rachel")).toBeInTheDocument();
    expect(screen.getByText("elevenlabs")).toBeInTheDocument();
    expect(screen.getByText("Hello")).toBeInTheDocument();
    expect(
      screen.getByText((_, element) => element?.textContent === "0:00–0:2.5"),
    ).toBeInTheDocument();
    const audio = screen.getByTestId("tts-audio");
    expect(audio).toHaveAttribute("src", "http://localhost:8000/media/runs/run-1/tts/narration.mp3");
  });

  it("renders footage clips with source badges", () => {
    render(<AgentResultView result={resultFor("footage")} />);
    expect(screen.getByText(/Total duration · 0:30/)).toBeInTheDocument();
    expect(screen.getByText("1 clip sourced")).toBeInTheDocument();
    expect(screen.getByText("pexels")).toBeInTheDocument();
    expect(screen.getByText("Drone shot of a coastline")).toBeInTheDocument();
    expect(screen.getByText("/media/runs/run-1/footage/scene_00.mp4")).toBeInTheDocument();
  });

  it("renders the final render with video player and specs", () => {
    render(<AgentResultView result={resultFor("render")} />);
    expect(screen.getByText("2:05")).toBeInTheDocument();
    expect(screen.getByText("1280 × 720")).toBeInTheDocument();
    expect(screen.getByText("24")).toBeInTheDocument();
    expect(screen.getByText("Burned in")).toBeInTheDocument();
    const video = screen.getByTestId("render-video");
    expect(video).toHaveAttribute("src", "http://localhost:8000/media/runs/run-1/render/video.mp4");
  });

  it("renders upload draft summary", () => {
    render(<AgentResultView result={resultFor("upload")} />);
    expect(screen.getByText("Upload title")).toBeInTheDocument();
    expect(screen.getByText("private")).toBeInTheDocument();
    expect(screen.getByText("Prepared draft — not published")).toBeInTheDocument();
  });

  it("renders nothing when output is null", () => {
    const result = resultFor("script");
    result.output = null;
    const { container } = render(<AgentResultView result={result} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("toggles raw JSON view", () => {
    render(<AgentResultView result={resultFor("trend")} />);
    expect(screen.queryByText(/"angle"/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "View raw JSON" }));
    expect(screen.getByText(/"angle"/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Hide raw JSON" }));
    expect(screen.queryByText(/"angle"/)).not.toBeInTheDocument();
  });
});
