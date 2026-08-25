"use client";

import { useState } from "react";
import type { ReactNode } from "react";
import {
  Check,
  ClipboardCopy,
  Download,
  ExternalLink,
  Eye,
  EyeOff,
  PlayCircle,
} from "lucide-react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { resolveMediaUrl } from "@/lib/api";
import { downloadTextFile, scriptToMarkdown } from "@/lib/script";
import type {
  AgentName,
  AgentOutput,
  AgentResult,
  CompetitorOutput,
  FootageOutput,
  QualityOutput,
  RenderOutput,
  ResearchOutput,
  ScriptOutput,
  SeoOutput,
  ThumbnailOutput,
  TrendOutput,
  TtsOutput,
  UploadOutput,
  VideoOutput,
  VoiceOutput,
} from "@/lib/types";

function formatDuration(totalSeconds: number): string {
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${minutes}:${seconds.toString().padStart(2, "0")}`;
}

function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  const onCopy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      toast.error("Clipboard unavailable");
    }
  };
  return (
    <Button variant="ghost" size="sm" onClick={onCopy}>
      {copied ? <Check className="size-3.5" /> : <ClipboardCopy className="size-3.5" />}
      {copied ? "Copied" : label}
    </Button>
  );
}

function Section({
  label,
  children,
  className = "",
}: {
  label: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={`rounded-lg border bg-muted/40 px-3 py-2.5 ${className}`}>
      <p className="text-[0.65rem] font-medium uppercase tracking-wide text-muted-foreground">
        {label}
      </p>
      <div className="mt-1 text-sm">{children}</div>
    </div>
  );
}

function TrendView({ output }: { output: TrendOutput }) {
  return (
    <div className="space-y-3">
      <Section label="Winning angle">
        <p className="font-medium">{output.angle}</p>
        <p className="mt-1 text-xs text-muted-foreground">Angle score: {output.score}/100</p>
      </Section>
      <ul className="space-y-2">
        {output.trends.map((trend, i) => (
          <li key={i} className="rounded-lg border px-3 py-2">
            <p className="text-sm font-medium">{trend.title}</p>
            <p className="text-xs text-muted-foreground">{trend.reason}</p>
          </li>
        ))}
      </ul>
    </div>
  );
}

function ResearchView({ output }: { output: ResearchOutput }) {
  return (
    <div className="space-y-3">
      <Section label="Summary">
        <p>{output.summary}</p>
      </Section>
      <ul className="space-y-2">
        {output.facts.map((fact, i) => (
          <li key={i} className="rounded-lg border px-3 py-2">
            <p className="text-sm">{fact.claim}</p>
            <p className="mt-1 text-xs text-muted-foreground">Source: {fact.source}</p>
          </li>
        ))}
      </ul>
    </div>
  );
}

function CompetitorView({ output }: { output: CompetitorOutput }) {
  return (
    <div className="space-y-3">
      <Section label="Differentiator">
        <p className="font-medium">{output.differentiator}</p>
      </Section>
      {output.videos.map((video, i) => (
        <div key={i} className="rounded-lg border px-3 py-2">
          <p className="text-sm font-medium">{video.title}</p>
          <p className="text-xs text-muted-foreground">{video.channel}</p>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {video.strengths.map((strength, j) => (
              <Badge key={j} variant="secondary" className="text-xs">
                + {strength}
              </Badge>
            ))}
            {video.weaknesses.map((weakness, j) => (
              <Badge key={j} variant="outline" className="text-xs text-destructive">
                − {weakness}
              </Badge>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}

function ScriptView({ output }: { output: ScriptOutput }) {
  const markdown = scriptToMarkdown(output);
  const filename = `${output.title.replace(/[^\w\- ]+/g, "").trim().replace(/\s+/g, "-") || "script"}.md`;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-base font-semibold">{output.title}</h3>
        <div className="flex items-center gap-1">
          <Button
            variant="outline"
            size="sm"
            onClick={() => downloadTextFile(filename, markdown)}
          >
            <Download className="size-3.5" />
            Download .md
          </Button>
          <CopyButton text={markdown} label="Copy script" />
        </div>
      </div>
      <div className="rounded-lg border-l-4 border-primary bg-muted/40 px-3 py-2">
        <p className="text-[0.65rem] font-medium uppercase tracking-wide text-muted-foreground">
          Hook
        </p>
        <p className="mt-0.5 text-sm">{output.hook}</p>
      </div>
      {output.sections.map((section, i) => (
        <div key={i} className="rounded-lg border px-3 py-2">
          <p className="text-sm font-semibold">
            {i + 1}. {section.heading}
          </p>
          <p className="mt-1 whitespace-pre-wrap text-sm text-muted-foreground">{section.body}</p>
        </div>
      ))}
      <div className="rounded-lg border px-3 py-2">
        <p className="text-[0.65rem] font-medium uppercase tracking-wide text-muted-foreground">
          Call to action
        </p>
        <p className="mt-0.5 text-sm">{output.cta}</p>
      </div>
    </div>
  );
}

function SeoView({ output }: { output: SeoOutput }) {
  return (
    <div className="space-y-3">
      <div className="flex items-start justify-between gap-2">
        <Section label="Title" className="min-w-0 flex-1">
          <p className="font-medium">{output.title}</p>
        </Section>
        <CopyButton text={output.title} label="Copy" />
      </div>
      <div className="flex items-start justify-between gap-2">
        <Section label="Description" className="min-w-0 flex-1">
          <p>{output.description}</p>
        </Section>
        <CopyButton text={output.description} label="Copy" />
      </div>
      <div className="flex flex-wrap items-start gap-2">
        <Section label={`Tags (${output.tags.length})`} className="min-w-0 flex-1">
          <div className="flex flex-wrap gap-1.5">
            {output.tags.map((tag, i) => (
              <Badge key={i} variant="secondary" className="text-xs">
                {tag}
              </Badge>
            ))}
          </div>
        </Section>
        <Section label={`Keywords (${output.keywords.length})`} className="min-w-0 flex-1">
          <div className="flex flex-wrap gap-1.5">
            {output.keywords.map((keyword, i) => (
              <Badge key={i} variant="outline" className="text-xs">
                {keyword}
              </Badge>
            ))}
          </div>
        </Section>
      </div>
      <Section label="Category">
        <p>{output.category}</p>
      </Section>
    </div>
  );
}

function VoiceView({ output }: { output: VoiceOutput }) {
  return (
    <div className="space-y-3">
      <Section label="Narrator style">
        <p>{output.narrator_style}</p>
      </Section>
      <ul className="space-y-2">
        {output.lines.map((line, i) => (
          <li key={i} className="rounded-lg border px-3 py-2">
            <div className="flex items-center justify-between gap-2">
              <p className="text-[0.65rem] font-medium uppercase tracking-wide text-muted-foreground">
                {line.speaker}
              </p>
              <Badge variant="secondary" className="text-xs">
                {line.tone}
              </Badge>
            </div>
            <p className="mt-1 text-sm">{line.text}</p>
          </li>
        ))}
      </ul>
    </div>
  );
}

function VideoView({ output }: { output: VideoOutput }) {
  return (
    <div className="space-y-3">
      <Section label={`Total duration · ${formatDuration(output.total_duration_s)}`}>
        <p>
          {output.scenes.length} scene{output.scenes.length === 1 ? "" : "s"} planned
        </p>
      </Section>
      <ul className="space-y-2">
        {output.scenes.map((scene, i) => (
          <li key={i} className="rounded-lg border px-3 py-2">
            <div className="flex items-center justify-between gap-2">
              <p className="text-sm font-medium">
                Scene {i + 1}
                <span className="ml-2 font-mono text-xs text-muted-foreground">
                  {formatDuration(scene.duration_s)}
                </span>
              </p>
            </div>
            <p className="mt-1 text-sm text-muted-foreground">{scene.description}</p>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {scene.visuals.map((visual, j) => (
                <Badge key={j} variant="secondary" className="text-xs">
                  {visual}
                </Badge>
              ))}
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

function ThumbnailView({ output }: { output: ThumbnailOutput }) {
  const imageUrl = resolveMediaUrl(output.image_url);
  return (
    <div className="space-y-3">
      {imageUrl && (
        // eslint-disable-next-line @next/next/no-img-element -- runtime /media URL from the API host; not an image-optimizer domain
        <img
          src={imageUrl}
          alt={`Thumbnail: ${output.title_text}`}
          className="w-full rounded-lg border bg-black"
          data-testid="thumbnail-image"
        />
      )}
      <Section label="Title text">
        <p className="font-medium">{output.title_text}</p>
      </Section>
      <div className="flex flex-wrap items-start gap-2">
        <Section label="Source">
          <p>{output.source}</p>
        </Section>
        {output.frame_time_s !== null && output.frame_time_s !== undefined && (
          <Section label="Frame taken at">
            <p>{output.frame_time_s}s</p>
          </Section>
        )}
        {output.quadrant && (
          <Section label="Text quadrant">
            <p>{output.quadrant}</p>
          </Section>
        )}
        <Section label="Style">
          <p>{output.style}</p>
        </Section>
        <Section label="Palette">
          <div className="flex items-center gap-1.5">
            {output.colors.map((color, i) => (
              <span
                key={i}
                className="flex h-6 w-6 items-center justify-center rounded-full border text-[0.55rem]"
                style={{ backgroundColor: color }}
                title={color}
                aria-label={`Color ${color}`}
              />
            ))}
            <span className="ml-1 font-mono text-xs text-muted-foreground">
              {output.colors.join(" ")}
            </span>
          </div>
        </Section>
      </div>
      <Section label="Composition">
        <p>{output.composition}</p>
      </Section>
    </div>
  );
}

function QualityView({ output }: { output: QualityOutput }) {
  const scoreColor =
    output.score >= 85
      ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
      : output.score >= 70
        ? "bg-amber-500/15 text-amber-700 dark:text-amber-300"
        : "bg-red-500/15 text-red-700 dark:text-red-300";
  const decisionLabel =
    output.decision === "approve"
      ? "Approved"
      : output.decision === "revise"
        ? "Needs revision"
        : "Regenerate";
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between gap-2">
        <Section label="Quality score">
          <p className="text-lg font-semibold">{output.score} / 100</p>
        </Section>
        <Badge className={scoreColor}>{decisionLabel}</Badge>
      </div>
      {output.degradation.length > 0 && (
        <div
          className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2.5"
          data-testid="quality-degradation"
        >
          <p className="text-[0.65rem] font-medium uppercase tracking-wide text-amber-600 dark:text-amber-300">
            Degraded providers
          </p>
          <ul className="mt-1 space-y-1">
            {output.degradation.map((entry, i) => (
              <li key={i} className="text-sm">
                <span className="font-medium">{entry.component}</span>{" "}
                <span className="font-mono text-xs text-amber-600 dark:text-amber-300">
                  {entry.provider}
                </span>
                <span className="block text-xs text-muted-foreground">{entry.reason}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {output.dimensions.length > 0 && (
        <Section label={`Dimensions (${output.dimensions.length})`}>
          <ul className="space-y-1.5">
            {output.dimensions.map((dimension, i) => (
              <li key={i} className="flex items-center justify-between gap-2">
                <span>{dimension.name}</span>
                <span className="font-mono text-xs text-muted-foreground">
                  {dimension.score} / 100
                </span>
              </li>
            ))}
          </ul>
        </Section>
      )}
      {output.issues.length > 0 && (
        <Section label="Issues">
          <ul className="space-y-1">
            {output.issues.map((issue, i) => (
              <li key={i} className="text-sm text-destructive">
                • {issue}
              </li>
            ))}
          </ul>
        </Section>
      )}
      {output.fixes.length > 0 && (
        <Section label="Fixes">
          <ul className="space-y-1">
            {output.fixes.map((fix, i) => (
              <li key={i} className="text-sm">
                • {fix}
              </li>
            ))}
          </ul>
        </Section>
      )}
    </div>
  );
}

function TtsView({ output }: { output: TtsOutput }) {
  const audioUrl = resolveMediaUrl(output.audio_url);
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-start gap-2">
        <Section label={`Duration · ${formatDuration(output.duration_s)}`}>
          <p className="flex items-center gap-2">
            <span>{output.voice}</span>
            <Badge variant="secondary" className="text-xs">
              {output.source}
            </Badge>
          </p>
        </Section>
      </div>
      {audioUrl && (
        <audio
          controls
          src={audioUrl}
          preload="none"
          className="w-full"
          data-testid="tts-audio"
        />
      )}
      <Section label={`Segments (${output.segments.length})`}>
        <ul className="space-y-1">
          {output.segments.map((segment) => (
            <li key={segment.index} className="flex items-start justify-between gap-3 text-xs">
              <span className="shrink-0 font-mono text-muted-foreground">
                {formatDuration(segment.start_s)}–{formatDuration(segment.end_s)}
              </span>
              <span className="text-right">{segment.text}</span>
            </li>
          ))}
        </ul>
      </Section>
    </div>
  );
}

function FootageView({ output }: { output: FootageOutput }) {
  return (
    <div className="space-y-3">
      <Section label={`Total duration · ${formatDuration(output.total_duration_s)}`}>
        <p>
          {output.clips.length} clip{output.clips.length === 1 ? "" : "s"} sourced
        </p>
      </Section>
      <ul className="space-y-2">
        {output.clips.map((clip) => (
          <li key={clip.index} className="rounded-lg border px-3 py-2">
            <div className="flex items-center justify-between gap-2">
              <p className="text-sm font-medium">Clip {clip.index + 1}</p>
              <Badge variant="secondary" className="text-xs">
                {clip.source}
              </Badge>
            </div>
            <p className="mt-1 text-sm text-muted-foreground">{clip.description}</p>
            <p className="mt-1 font-mono text-xs text-muted-foreground">
              {formatDuration(clip.duration_s)}
            </p>
            {clip.url && (
              <a
                href={resolveMediaUrl(clip.url) ?? undefined}
                target="_blank"
                rel="noreferrer"
                className="mt-1 block break-all font-mono text-xs text-primary hover:underline"
              >
                {clip.url}
              </a>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

function RenderView({ output }: { output: RenderOutput }) {
  const videoUrl = resolveMediaUrl(output.video_url);
  const captionsUrl = resolveMediaUrl(output.captions_url);
  return (
    <div className="space-y-3">
      {videoUrl && (
        <video
          controls
          src={videoUrl}
          preload="metadata"
          className="max-h-72 w-full rounded-lg border bg-black"
          data-testid="render-video"
        />
      )}
      <div className="flex flex-wrap items-start gap-2">
        <Section label="Duration">
          <p>{formatDuration(output.duration_s)}</p>
        </Section>
        <Section label="Resolution">
          <p>
            {output.width} × {output.height}
          </p>
        </Section>
        <Section label="FPS">
          <p>{output.fps}</p>
        </Section>
        <Section label="Captions">
          <p>{output.captions ? "Burned in" : "None"}</p>
        </Section>
        {captionsUrl && (
          <Section label="Captions file">
            <a
              href={captionsUrl}
              target="_blank"
              rel="noreferrer"
              className="font-mono text-xs text-primary hover:underline"
            >
              captions.srt
            </a>
          </Section>
        )}
      </div>
    </div>
  );
}

function UploadView({ output }: { output: UploadOutput }) {
  const uploaded = output.status === "uploaded" && !!output.video_url;
  return (
    <div className="space-y-3">
      {uploaded ? (
        <div className="space-y-2 rounded-lg border border-red-400/30 bg-red-500/10 px-3 py-3">
          <div className="flex flex-wrap items-center gap-2">
            <PlayCircle className="size-4 text-red-300" />
            <span className="text-sm font-medium text-red-100">Published to YouTube</span>
            <Badge variant="outline" className="border-white/15 text-xs capitalize">
              {output.visibility}
            </Badge>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button asChild variant="outline" size="sm" className="border-red-400/30 bg-red-500/10">
              <a href={output.video_url ?? undefined} target="_blank" rel="noreferrer">
                <PlayCircle className="size-3.5" /> Watch <ExternalLink className="size-3" />
              </a>
            </Button>
            {output.studio_url && (
              <Button asChild variant="outline" size="sm">
                <a href={output.studio_url} target="_blank" rel="noreferrer">
                  Open in Studio <ExternalLink className="size-3" />
                </a>
              </Button>
            )}
          </div>
          {output.video_id && (
            <p className="font-mono text-xs text-muted-foreground">id: {output.video_id}</p>
          )}
        </div>
      ) : (
        <div className="rounded-lg border border-white/10 bg-muted/40 px-3 py-2.5">
          <p className="text-sm font-medium">Prepared draft — not published</p>
          <p className="mt-0.5 text-xs text-muted-foreground">
            The upload package is ready. A run publishes only when it&apos;s in real mode, passes the
            quality gate, and <code className="font-mono">YOUTUBE_UPLOAD_ENABLED</code> is set with
            valid credentials.
          </p>
        </div>
      )}
      <Section label="Title">
        <p className="font-medium">{output.title}</p>
      </Section>
      <Section label="Description">
        <p className="whitespace-pre-wrap">{output.description}</p>
      </Section>
      <div className="flex flex-wrap items-start gap-2">
        <Section label="Scheduled">
          <p>{output.scheduled_time || "—"}</p>
        </Section>
        <Section label="Visibility">
          <p className="capitalize">{output.visibility}</p>
        </Section>
      </div>
    </div>
  );
}

function AgentView({ agent, output }: { agent: AgentName; output: AgentOutput }) {
  switch (agent) {
    case "trend":
      return <TrendView output={output as TrendOutput} />;
    case "research":
      return <ResearchView output={output as ResearchOutput} />;
    case "competitor":
      return <CompetitorView output={output as CompetitorOutput} />;
    case "script":
      return <ScriptView output={output as ScriptOutput} />;
    case "seo":
      return <SeoView output={output as SeoOutput} />;
    case "voice":
      return <VoiceView output={output as VoiceOutput} />;
    case "video":
      return <VideoView output={output as VideoOutput} />;
    case "tts":
      return <TtsView output={output as TtsOutput} />;
    case "footage":
      return <FootageView output={output as FootageOutput} />;
    case "render":
      return <RenderView output={output as RenderOutput} />;
    case "thumbnail":
      return <ThumbnailView output={output as ThumbnailOutput} />;
    case "quality":
      return <QualityView output={output as QualityOutput} />;
    case "upload":
      return <UploadView output={output as UploadOutput} />;
  }
}

export function AgentResultView({ result }: { result: AgentResult }) {
  const [showRaw, setShowRaw] = useState(false);
  if (!result.output) return null;
  return (
    <div className="space-y-3">
      <AgentView agent={result.agent} output={result.output} />
      <Button variant="ghost" size="sm" onClick={() => setShowRaw((v) => !v)}>
        {showRaw ? <EyeOff className="size-3.5" /> : <Eye className="size-3.5" />}
        {showRaw ? "Hide raw JSON" : "View raw JSON"}
      </Button>
      {showRaw && (
        <pre className="max-h-64 overflow-auto rounded-lg bg-muted p-3 font-mono text-xs">
          {JSON.stringify(result.output, null, 2)}
        </pre>
      )}
    </div>
  );
}
