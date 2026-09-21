"use client";

import { useQuery } from "@tanstack/react-query";
import {
  BadgeCheck,
  CircleSlash,
  Clapperboard,
  Mic,
  ShieldCheck,
  Sparkles,
  TriangleAlert,
  Upload,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { getReadiness } from "@/lib/api";
import type { Readiness } from "@/lib/types";

type ChipState = "ready" | "free" | "warn" | "off";

interface Chip {
  key: string;
  label: string;
  hint: string;
  state: ChipState;
  icon: typeof Sparkles;
}

const STATE_STYLES: Record<ChipState, string> = {
  ready: "border-emerald-400/30 bg-emerald-500/10 text-emerald-200",
  free: "border-teal-400/30 bg-teal-500/10 text-teal-200",
  warn: "border-amber-400/30 bg-amber-500/10 text-amber-200",
  off: "border-white/10 bg-white/[0.03] text-muted-foreground",
};

const STATE_DOT: Record<ChipState, string> = {
  ready: "bg-emerald-400 shadow-[0_0_8px_oklch(0.75_0.18_160)]",
  free: "bg-teal-400 shadow-[0_0_8px_oklch(0.75_0.12_190)]",
  warn: "bg-amber-400 shadow-[0_0_8px_oklch(0.8_0.15_75)]",
  off: "bg-white/25",
};

/** Derive the provider chips (shared by the full card and the compact strip). */
/** Derive the provider chips (shared by the full card and the compact strip). */
export function readinessChips(r: Readiness): Chip[] {
  let llm: Chip;
  if (r.llm_provider === "openai" && r.openai) {
    llm = {
      key: "llm",
      label: "OpenAI",
      hint: `${r.openai_model || "gpt-4o"} · script, research, SEO, quality`,
      state: "ready",
      icon: Sparkles,
    };
  } else if (r.llm_provider === "groq" && r.groq) {
    llm = {
      key: "llm",
      label: "Groq",
      hint: `${r.groq_model || "llama-3.3"} · fast inference`,
      state: "ready",
      icon: Sparkles,
    };
  } else if (r.gemini) {
    llm = {
      key: "llm",
      label: "Gemini",
      hint: `${r.gemini_model} · script, research, SEO, quality`,
      state: "ready",
      icon: Sparkles,
    };
  } else {
    llm = {
      key: "llm",
      label: "LLM off",
      hint: "no LLM key configured — mock output",
      state: "off",
      icon: Sparkles,
    };
  }

  const voice: Chip = r.elevenlabs
    ? { key: "voice", label: "ElevenLabs", hint: "premium narration", state: "ready", icon: Mic }
    : { key: "voice", label: "edge-TTS", hint: "free neural narration (no key)", state: "free", icon: Mic };

  let footage: Chip;
  if (r.avatar_enabled && r.avatar_ready) {
    footage = { key: "footage", label: `Avatar · ${r.avatar_provider}`, hint: "AI presenter clip", state: "ready", icon: Clapperboard };
  } else if (r.avatar_enabled && !r.avatar_ready) {
    footage = { key: "footage", label: "Avatar incomplete", hint: "enabled but missing key/face — will fall back", state: "warn", icon: Clapperboard };
  } else if (r.pexels) {
    const orientLabel = r.video_orientation === "portrait" ? "Pexels · 9:16" : "Pexels · 16:9";
    footage = { key: "footage", label: orientLabel, hint: "stock footage", state: "ready", icon: Clapperboard };
  } else {
    footage = { key: "footage", label: "Generated stills", hint: "no Pexels/avatar — may block upload", state: "warn", icon: Clapperboard };
  }

  let upload: Chip;
  if (r.youtube_ready) {
    upload = { key: "upload", label: `YouTube · ${r.youtube_privacy_status}`, hint: "will publish approved runs", state: "ready", icon: Upload };
  } else if (r.youtube_upload_enabled) {
    upload = { key: "upload", label: "YouTube creds missing", hint: "enabled but credentials incomplete", state: "warn", icon: Upload };
  } else {
    upload = { key: "upload", label: "Upload off", hint: "prepares a draft, never publishes", state: "off", icon: Upload };
  }

  return [llm, voice, footage, upload];
}

/** One-line plain-English summary of what a run will do right now. */
function summarize(r: Readiness): string {
  if (r.mock) {
    return "Mock mode — deterministic sample output. Add GEMINI_API_KEY to .env for real AI script, research and quality.";
  }
  const voice = r.elevenlabs ? "ElevenLabs voice" : "free edge-TTS voice";
  const footage =
    r.avatar_enabled && r.avatar_ready
      ? "avatar footage"
      : r.pexels
        ? "Pexels footage"
        : "generated stills";
  const publish = r.youtube_ready
    ? `publishes to YouTube (${r.youtube_privacy_status})`
    : "prepares a draft (upload off)";
  return `Real AI · ${voice} · ${footage} · ${publish}. Uploads still require a quality score ≥ ${r.quality_approve_threshold}.`;
}

function ChipView({ chip, compact }: { chip: Chip; compact: boolean }) {
  const Icon = chip.icon;
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium ${STATE_STYLES[chip.state]}`}
      title={chip.hint}
    >
      <span className={`size-1.5 shrink-0 rounded-full ${STATE_DOT[chip.state]}`} />
      {!compact && <Icon className="size-3.5 opacity-80" />}
      {chip.label}
    </span>
  );
}

function ModeBadge({ mock }: { mock: boolean }) {
  return mock ? (
    <Badge className="gap-1 border-white/10 bg-white/5 text-muted-foreground">
      <CircleSlash className="size-3" /> MOCK
    </Badge>
  ) : (
    <Badge className="gap-1 border-emerald-400/30 bg-emerald-500/15 text-emerald-200">
      <BadgeCheck className="size-3" /> REAL
    </Badge>
  );
}

/**
 * Readiness panel: mode + provider chips + what a run will actually do.
 * `compact` renders a slim strip (project view); default is a full card
 * (settings). Never shows a secret — the backend returns booleans only.
 */
export function ReadinessPanel({ compact = false }: { compact?: boolean }) {
  const { data: r, isLoading, isError } = useQuery({
    queryKey: ["readiness"],
    queryFn: getReadiness,
    staleTime: 15_000,
  });

  if (isLoading || isError || !r) {
    if (compact) return null; // stay out of the way on the project view
    return (
      <Card className="rounded-2xl border-white/10 bg-card/60 backdrop-blur">
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <ShieldCheck className="size-4" /> Provider readiness
          </CardTitle>
          <CardDescription>
            {isError
              ? "Couldn't reach the backend to read provider readiness."
              : "Checking which providers are configured…"}
          </CardDescription>
        </CardHeader>
      </Card>
    );
  }

  const chips = readinessChips(r);

  if (compact) {
    return (
      <div
        className="flex flex-wrap items-center gap-2 rounded-xl border border-white/10 bg-white/[0.02] px-3 py-2"
        data-testid="readiness-strip"
      >
        <ModeBadge mock={r.mock} />
        <span className="h-4 w-px bg-white/10" />
        {chips.map((chip) => (
          <ChipView key={chip.key} chip={chip} compact />
        ))}
        {!r.mock && !r.youtube_ready && (
          <span className="ml-auto text-[0.7rem] text-muted-foreground">
            Upload off — runs finish as a draft
          </span>
        )}
      </div>
    );
  }

  const anyWarn = chips.some((c) => c.state === "warn");

  return (
    <Card className="rounded-2xl border-white/10 bg-card/60 backdrop-blur" data-testid="readiness-panel">
      <CardHeader>
        <div className="flex items-center justify-between gap-2">
          <CardTitle className="flex items-center gap-2">
            <ShieldCheck className="size-4" /> Provider readiness
          </CardTitle>
          <ModeBadge mock={r.mock} />
        </div>
        <CardDescription>{summarize(r)}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="flex flex-wrap gap-2">
          {chips.map((chip) => (
            <ChipView key={chip.key} chip={chip} compact={false} />
          ))}
        </div>
        {anyWarn && (
          <p className="flex items-start gap-1.5 text-xs text-amber-300/90">
            <TriangleAlert className="mt-0.5 size-3.5 shrink-0" />
            Amber providers work but will degrade or hold the upload. See{" "}
            <code className="font-mono">docs/REAL_MODE.md</code> to complete setup.
          </p>
        )}
        <div className="flex flex-wrap gap-x-4 gap-y-1 border-t border-white/5 pt-3 font-mono text-[0.7rem] text-muted-foreground">
          <span>approve ≥ {r.quality_approve_threshold}</span>
          <span>revise ≥ {r.quality_revise_threshold}</span>
          <span>budget ${r.cost_budget_usd.toFixed(2)}/run</span>
          <span>{r.render_width}×{r.render_height}</span>
        </div>
        <p className="text-[0.7rem] text-muted-foreground/70">
          Read-only — configured in <code className="font-mono">.env</code>, never shows a key value.
        </p>
      </CardContent>
    </Card>
  );
}
