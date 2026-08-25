import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { RunDiagnostics, classifyFailure } from "@/components/run-diagnostics";
import type { AgentName, AgentResult, AgentStatus, QualityOutput } from "@/lib/types";

function ar(
  partial: Partial<AgentResult> & { agent: AgentName; status: AgentStatus },
): AgentResult {
  return {
    contract_version: 1,
    input_tokens: 0,
    output_tokens: 0,
    cost_usd: 0,
    output: null,
    error: null,
    created_at: "2026-08-24T00:00:00Z",
    ...partial,
  };
}

const quality: QualityOutput = {
  dimensions: [],
  score: 52,
  decision: "revise",
  issues: ["Narration is synthetic", "All footage is generated"],
  fixes: ["Add real narration (edge-TTS)", "Use Pexels footage"],
  approved: false,
  degradation: [],
};

const gateResults: AgentResult[] = [
  ar({ agent: "script", status: "completed" }),
  ar({ agent: "quality", status: "completed", output: quality }),
  ar({
    agent: "upload",
    status: "failed",
    error: "blocked: quality approval required (approved=false)",
  }),
];

describe("classifyFailure", () => {
  it("returns null for a run that did not fail", () => {
    expect(classifyFailure({ status: "completed", error: null }, [])).toBeNull();
    expect(classifyFailure({ status: "running", error: null }, [])).toBeNull();
    expect(classifyFailure({ status: "pending", error: null }, [])).toBeNull();
  });

  it("classifies a cancelled run", () => {
    const dx = classifyFailure({ status: "cancelled", error: null }, []);
    expect(dx?.kind).toBe("cancelled");
    expect(dx?.actions.some((a) => a.type === "rerun")).toBe(true);
  });

  it("classifies a quality-gate block, not a crash, and surfaces the quality report", () => {
    const dx = classifyFailure(
      { status: "failed", error: "blocked: quality approval required (approved=false)" },
      gateResults,
    );
    expect(dx?.kind).toBe("gate");
    expect(dx?.quality?.issues).toEqual(quality.issues);
    expect(dx?.detail).toContain("52/100");
    // recovery: regenerate from script, re-run quality, and a fresh run
    const agents = dx?.actions.filter((a) => a.type === "regenerate").map((a) => a.agent);
    expect(agents).toContain("script");
    expect(agents).toContain("quality");
    expect(dx?.actions.some((a) => a.type === "rerun")).toBe(true);
  });

  it("classifies a cost-budget stop", () => {
    const dx = classifyFailure(
      { status: "failed", error: "cost budget exceeded: $0.5000 > $0.30" },
      [],
    );
    expect(dx?.kind).toBe("budget");
  });

  it("classifies an open circuit and offers to retry the failing stage", () => {
    const dx = classifyFailure(
      {
        status: "failed",
        error: "circuit open: agent failed 3 times in a row; no further attempts",
      },
      [ar({ agent: "tts", status: "failed", error: "boom" })],
    );
    expect(dx?.kind).toBe("circuit");
    expect(dx?.failedAgent).toBe("tts");
    expect(dx?.actions.some((a) => a.type === "regenerate" && a.agent === "tts")).toBe(true);
  });

  it("distinguishes a timeout from a generic crash", () => {
    const timeout = classifyFailure(
      { status: "failed", error: "aborted: agent timed out" },
      [ar({ agent: "render", status: "failed", error: "aborted: agent timed out" })],
    );
    expect(timeout?.kind).toBe("timeout");
    expect(timeout?.failedAgent).toBe("render");

    const crash = classifyFailure(
      { status: "failed", error: "unexpected" },
      [ar({ agent: "script", status: "failed", error: "ValueError: bad" })],
    );
    expect(crash?.kind).toBe("crash");
    expect(crash?.failedAgent).toBe("script");
  });
});

describe("RunDiagnostics", () => {
  it("renders nothing for a healthy run", () => {
    const { container } = render(
      <RunDiagnostics
        run={{ status: "completed", error: null }}
        results={[]}
        onRegenerate={() => {}}
        onRerun={() => {}}
      />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("explains a gate block reassuringly and wires the recovery actions", () => {
    const onRegenerate = vi.fn();
    const onRerun = vi.fn();
    render(
      <RunDiagnostics
        run={{ status: "failed", error: "blocked: quality approval required (approved=false)" }}
        results={gateResults}
        onRegenerate={onRegenerate}
        onRerun={onRerun}
      />,
    );
    expect(screen.getByText("Held by the quality gate")).toBeInTheDocument();
    expect(screen.getByText(/Narration is synthetic/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Regenerate from Script/i }));
    expect(onRegenerate).toHaveBeenCalledWith("script");

    fireEvent.click(screen.getByRole("button", { name: /fresh run/i }));
    expect(onRerun).toHaveBeenCalledTimes(1);
  });
});
