"use client";

import { useQuery } from "@tanstack/react-query";
import { ExternalLink, FileVideo, PlayCircle, Receipt } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { getRunManifest, resolveMediaUrl } from "@/lib/api";
import type { RunManifest } from "@/lib/types";

// Provider values that mean "fell back / not the real thing".
const FALLBACK_VALUES = new Set([
  "mock",
  "synthetic",
  "generated",
  "concept",
  "gradient",
  "n/a",
  "none",
  "unknown",
  "",
]);

const STAGE_LABELS: Array<{ key: keyof RunManifest["providers"]; label: string }> = [
  { key: "llm", label: "Script / LLM" },
  { key: "research", label: "Research" },
  { key: "tts", label: "Narration" },
  { key: "footage", label: "Footage" },
  { key: "render", label: "Render" },
  { key: "thumbnail", label: "Thumbnail" },
  { key: "upload", label: "Upload" },
];

function isFallback(value: string): boolean {
  return FALLBACK_VALUES.has((value ?? "").toLowerCase());
}

function StageChip({ label, value }: { label: string; value: string }) {
  const fallback = isFallback(value);
  return (
    <div className="rounded-lg border border-white/10 bg-white/[0.02] px-3 py-2">
      <p className="text-[0.6rem] font-medium uppercase tracking-wide text-muted-foreground">
        {label}
      </p>
      <p
        className={`mt-0.5 flex items-center gap-1.5 truncate font-mono text-xs ${
          fallback ? "text-amber-300/90" : "text-emerald-200"
        }`}
        title={value}
      >
        <span
          className={`size-1.5 shrink-0 rounded-full ${
            fallback ? "bg-amber-400" : "bg-emerald-400"
          }`}
        />
        {value || "n/a"}
      </p>
    </div>
  );
}

function fmtDuration(total: number | null): string {
  if (!total && total !== 0) return "—";
  const m = Math.floor(total / 60);
  const s = Math.round(total % 60);
  return `${m}:${s.toString().padStart(2, "0")}`;
}

/**
 * The run's honest bill of materials — mode, provider-per-stage, cost, video
 * specs, the YouTube result, and any degradation. Renders only once the
 * manifest exists (written when the run completes); silent before that.
 */
export function RunManifestPanel({ runId }: { runId: string }) {
  const { data: m } = useQuery({
    queryKey: ["run-manifest", runId],
    queryFn: () => getRunManifest(runId),
    retry: false,
  });

  if (!m) return null;

  const yt = m.youtube;
  const uploaded = yt?.status === "uploaded" && yt?.url;
  const thumb = resolveMediaUrl(m.thumbnail_url);

  return (
    <Card
      className="rounded-2xl border-white/10 bg-card/60 backdrop-blur"
      data-testid="run-manifest-panel"
    >
      <CardHeader>
        <div className="flex items-center justify-between gap-2">
          <CardTitle className="flex items-center gap-2 text-base">
            <Receipt className="size-4" /> Bill of materials
          </CardTitle>
          <div className="flex items-center gap-2">
            <span className="font-mono text-sm text-white">
              ${m.cost.estimated_usd.toFixed(2)}
            </span>
            <Badge
              className={
                m.mode === "premium"
                  ? "border-amber-400/30 bg-amber-500/15 text-amber-200"
                  : "border-emerald-400/30 bg-emerald-500/15 text-emerald-200"
              }
            >
              {m.mode}
            </Badge>
          </div>
        </div>
        <CardDescription>
          Exactly what produced this video, and which provider ran at each stage.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4">
          {STAGE_LABELS.map(({ key, label }) => (
            <StageChip key={key} label={label} value={m.providers[key]} />
          ))}
        </div>

        <div className="flex flex-wrap gap-x-4 gap-y-1 border-t border-white/5 pt-3 font-mono text-[0.7rem] text-muted-foreground">
          <span className="inline-flex items-center gap-1">
            <FileVideo className="size-3.5" />
            {m.video.width && m.video.height ? `${m.video.width}×${m.video.height}` : "—"}
          </span>
          <span>{m.video.fps ? `${m.video.fps} fps` : "—"}</span>
          <span>{fmtDuration(m.video.duration_s)}</span>
          <span>{m.video.captions_burned ? "captions burned-in" : "no captions"}</span>
        </div>

        {uploaded ? (
          <a
            href={yt.url ?? undefined}
            target="_blank"
            rel="noreferrer"
            className="flex items-center justify-between gap-2 rounded-xl border border-red-400/30 bg-red-500/10 px-3 py-2.5 transition-colors hover:bg-red-500/15"
          >
            <span className="flex items-center gap-2 text-sm font-medium text-red-100">
              <PlayCircle className="size-4" />
              Published to YouTube
              {yt.visibility && (
                <Badge variant="outline" className="border-white/15 text-xs capitalize">
                  {yt.visibility}
                </Badge>
              )}
            </span>
            <ExternalLink className="size-4 text-red-200" />
          </a>
        ) : (
          <p className="rounded-xl border border-white/10 bg-white/[0.02] px-3 py-2 text-xs text-muted-foreground">
            Not published — the upload stage prepared a draft
            {yt?.status && yt.status !== "n/a" ? ` (${yt.status})` : ""}. Enable{" "}
            <code className="font-mono">YOUTUBE_UPLOAD_ENABLED</code> and pass the quality gate to publish.
          </p>
        )}

        {m.degradation.length > 0 && (
          <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 px-3 py-2.5">
            <p className="text-[0.65rem] font-medium uppercase tracking-wide text-amber-300">
              Degraded ({m.degradation.length})
            </p>
            <ul className="mt-1 space-y-1">
              {m.degradation.map((d, i) => (
                <li key={i} className="text-xs">
                  <span className="font-medium text-amber-100">{d.component}</span>{" "}
                  <span className="font-mono text-amber-300">{d.provider}</span>
                  <span className="block text-muted-foreground">{d.reason}</span>
                </li>
              ))}
            </ul>
          </div>
        )}

        {thumb && (
          // eslint-disable-next-line @next/next/no-img-element -- runtime /media URL from the API host
          <img
            src={thumb}
            alt="Generated thumbnail"
            className="w-full rounded-lg border border-white/10 bg-black"
          />
        )}
      </CardContent>
    </Card>
  );
}
