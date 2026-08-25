"use client";

import type { ReactNode } from "react";
import {
  Ban,
  Clock,
  Coins,
  RotateCcw,
  ShieldAlert,
  Sparkles,
  XCircle,
  Zap,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { AGENT_META } from "@/lib/pipeline";
import type { AgentName, AgentResult, QualityOutput, RunStatus } from "@/lib/types";

// Mirrors backend orchestrator messages (app/pipeline/orchestrator.py).
const GATE_PREFIX = "blocked: quality approval required";
const BUDGET_PREFIX = "cost budget exceeded";
const CIRCUIT_PREFIX = "circuit open";
const TIMEOUT_MSG = "aborted: agent timed out";

export type FailureKind =
  | "gate"
  | "budget"
  | "circuit"
  | "timeout"
  | "crash"
  | "cancelled";

export interface DiagnosisAction {
  label: string;
  type: "regenerate" | "rerun";
  agent?: AgentName;
}

export interface Diagnosis {
  kind: FailureKind;
  title: string;
  detail: string;
  failedAgent: AgentName | null;
  quality: QualityOutput | null;
  notes: string[];
  actions: DiagnosisAction[];
}

interface RunLike {
  status: RunStatus;
  error: string | null;
}

/**
 * Classify a terminal run into a human-meaningful failure. Pure and
 * dependency-free so it can be unit-tested. Returns null when the run did not
 * fail (pending/running/completed).
 */
export function classifyFailure(run: RunLike, results: AgentResult[]): Diagnosis | null {
  if (run.status === "cancelled") {
    return {
      kind: "cancelled",
      title: "Run cancelled",
      detail: "You stopped this run. Nothing was published.",
      failedAgent: null,
      quality: null,
      notes: [],
      actions: [{ label: "Start a fresh run", type: "rerun" }],
    };
  }
  if (run.status !== "failed") return null;

  const err = run.error ?? "";
  const failedResult = [...results].reverse().find((r) => r.status === "failed") ?? null;
  const failedAgent = failedResult?.agent ?? null;
  const qualityResult = results.find((r) => r.agent === "quality" && r.status === "completed");
  const quality = (qualityResult?.output ?? null) as QualityOutput | null;

  if (err.startsWith(GATE_PREFIX)) {
    const score = quality?.score;
    return {
      kind: "gate",
      title: "Held by the quality gate",
      detail:
        "This is the quality gate working — not a crash. The video was produced, " +
        "but it didn't clear the bar to publish" +
        (score !== undefined ? `, scoring ${score}/100.` : "."),
      failedAgent: "upload",
      quality,
      notes: [
        "To pass: use real narration (edge-TTS is free) and real footage (Pexels is free), and give a sharper brief.",
        "Or lower QUALITY_APPROVE_THRESHOLD in .env if the bar is stricter than you need.",
      ],
      actions: [
        { label: "Regenerate from Script", type: "regenerate", agent: "script" },
        { label: "Re-run quality check", type: "regenerate", agent: "quality" },
        { label: "Start a fresh run", type: "rerun" },
      ],
    };
  }

  if (err.startsWith(BUDGET_PREFIX)) {
    return {
      kind: "budget",
      title: "Stopped at the cost budget",
      detail: err,
      failedAgent,
      quality: null,
      notes: ["Raise COST_BUDGET_USD in .env for longer scripts, then run again."],
      actions: [{ label: "Start a fresh run", type: "rerun" }],
    };
  }

  if (err.startsWith(CIRCUIT_PREFIX)) {
    return {
      kind: "circuit",
      title: "Too many failures — stopped retrying",
      detail: err,
      failedAgent,
      quality: null,
      notes: [
        "The same stage failed repeatedly, so the circuit breaker opened. A fresh run resets it.",
      ],
      actions: [
        ...(failedAgent
          ? ([{ label: `Retry ${AGENT_META[failedAgent].role}`, type: "regenerate", agent: failedAgent }] as DiagnosisAction[])
          : []),
        { label: "Start a fresh run", type: "rerun" },
      ],
    };
  }

  const isTimeout = failedResult?.error === TIMEOUT_MSG;
  const agentRole = failedAgent ? AGENT_META[failedAgent].role : "a stage";
  return {
    kind: isTimeout ? "timeout" : "crash",
    title: isTimeout ? `${agentRole} timed out` : `${agentRole} failed`,
    detail: failedResult?.error || err || "The pipeline stopped unexpectedly.",
    failedAgent,
    quality: null,
    notes: isTimeout
      ? ["Increase AGENT_TIMEOUT_S in .env if this stage legitimately needs longer (e.g. avatar or upload)."]
      : ["Retry the failed stage — it resumes from there and keeps the earlier work."],
    actions: [
      ...(failedAgent
        ? ([{ label: `Retry ${agentRole}`, type: "regenerate", agent: failedAgent }] as DiagnosisAction[])
        : []),
      { label: "Start a fresh run", type: "rerun" },
    ],
  };
}

const KIND_STYLES: Record<FailureKind, { border: string; icon: typeof ShieldAlert; iconColor: string }> = {
  gate: { border: "border-amber-500/30 bg-amber-500/[0.07]", icon: ShieldAlert, iconColor: "text-amber-300" },
  budget: { border: "border-amber-500/30 bg-amber-500/[0.07]", icon: Coins, iconColor: "text-amber-300" },
  circuit: { border: "border-red-500/30 bg-red-500/[0.06]", icon: Zap, iconColor: "text-red-300" },
  timeout: { border: "border-amber-500/30 bg-amber-500/[0.07]", icon: Clock, iconColor: "text-amber-300" },
  crash: { border: "border-red-500/30 bg-red-500/[0.06]", icon: XCircle, iconColor: "text-red-300" },
  cancelled: { border: "border-white/10 bg-white/[0.02]", icon: Ban, iconColor: "text-muted-foreground" },
};

function List({ label, items, tone }: { label: string; items: string[]; tone: "issue" | "fix" }) {
  if (items.length === 0) return null;
  return (
    <div>
      <p className="text-[0.65rem] font-medium uppercase tracking-wide text-muted-foreground">{label}</p>
      <ul className="mt-1 space-y-0.5">
        {items.slice(0, 3).map((it, i) => (
          <li key={i} className={`text-xs ${tone === "issue" ? "text-red-200/90" : "text-emerald-200/90"}`}>
            • {it}
          </li>
        ))}
      </ul>
    </div>
  );
}

/**
 * Distinct, friendly explanation of *why* a run ended — so a quality-gate hold
 * reads as "the gate did its job", not "it crashed" — with one-click recovery.
 */
export function RunDiagnostics({
  run,
  results,
  onRegenerate,
  onRerun,
  busy = false,
}: {
  run: RunLike;
  results: AgentResult[];
  onRegenerate: (agent: AgentName) => void;
  onRerun: () => void;
  busy?: boolean;
}): ReactNode {
  const dx = classifyFailure(run, results);
  if (!dx) return null;
  const style = KIND_STYLES[dx.kind];
  const Icon = style.icon;

  return (
    <div className={`rounded-2xl border p-4 ${style.border}`} data-testid="run-diagnostics">
      <div className="flex items-start gap-3">
        <span className={`mt-0.5 shrink-0 ${style.iconColor}`}>
          <Icon className="size-5" />
        </span>
        <div className="min-w-0 flex-1 space-y-3">
          <div>
            <p className="text-sm font-semibold text-white">{dx.title}</p>
            <p className="mt-0.5 text-sm text-muted-foreground">{dx.detail}</p>
          </div>

          {dx.quality && (dx.quality.issues.length > 0 || dx.quality.fixes.length > 0) && (
            <div className="grid gap-3 rounded-xl border border-white/10 bg-black/20 p-3 sm:grid-cols-2">
              <List label="Why" items={dx.quality.issues} tone="issue" />
              <List label="How to pass" items={dx.quality.fixes} tone="fix" />
            </div>
          )}

          {dx.notes.length > 0 && (
            <ul className="space-y-1">
              {dx.notes.map((n, i) => (
                <li key={i} className="text-xs text-muted-foreground">
                  {n}
                </li>
              ))}
            </ul>
          )}

          <div className="flex flex-wrap gap-2 pt-1">
            {dx.actions.map((a, i) => (
              <Button
                key={i}
                size="sm"
                variant="outline"
                disabled={busy}
                className="rounded-lg border-white/10 bg-white/[0.03]"
                onClick={() => (a.type === "rerun" ? onRerun() : a.agent && onRegenerate(a.agent))}
              >
                {a.type === "rerun" ? <RotateCcw className="size-3.5" /> : <Sparkles className="size-3.5" />}
                {a.label}
              </Button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
