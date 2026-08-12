import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { AgentResultView } from "@/components/agent-results";
import type { AgentResult, AgentOutput, AgentName } from "@/lib/types";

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
  thumbnail: {
    title_text: "3-6 words",
    style: "clean minimal",
    colors: ["#0ea5e9", "#ffffff"],
    composition: "Subject left",
  },
  quality: {
    dimensions: [{ name: "Accuracy", score: 90 }],
    score: 9,
    decision: "approve",
    issues: ["An issue"],
    fixes: ["A fix"],
    approved: true,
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

  it("renders quality verdict with score and issues", () => {
    render(<AgentResultView result={resultFor("quality")} />);
    expect(screen.getByText("9/10")).toBeInTheDocument();
    expect(screen.getByText("Approved")).toBeInTheDocument();
    expect(screen.getByText("• An issue")).toBeInTheDocument();
    expect(screen.getByText("• A fix")).toBeInTheDocument();
  });

  it("renders upload draft summary", () => {
    render(<AgentResultView result={resultFor("upload")} />);
    expect(screen.getByText("Upload title")).toBeInTheDocument();
    expect(screen.getByText("private")).toBeInTheDocument();
    expect(screen.getByText(/Draft only/)).toBeInTheDocument();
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
