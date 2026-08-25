"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  AudioLines,
  CheckCircle2,
  ClipboardList,
  Coins,
  DollarSign,
  FileText,
  Film,
  Image as ImageIcon,
  ListVideo,
  Mic,
  MonitorPlay,
  Play,
  RotateCcw,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
  Tag,
  Trash2,
  TrendingUp,
  Upload,
  Users,
  XCircle,
} from "lucide-react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

import { PipelineBoard } from "@/components/pipeline-board";
import { AgentResultView } from "@/components/agent-results";
import { ReadinessPanel } from "@/components/readiness-panel";
import { RunManifestPanel } from "@/components/run-manifest-panel";
import { RunDiagnostics } from "@/components/run-diagnostics";
import {
  cancelRun,
  createRun,
  deleteProject,
  getProject,
  getProjectStats,
  getRun,
  getRunManifest,
  listProjectRuns,
  rerun,
  retryAgent,
} from "@/lib/api";
import { AGENT_ACCENTS, AGENT_META, STATUS_BADGE_STYLES } from "@/lib/pipeline";
import type { AgentName, AgentResult, ProjectStats, Run, RunStatus } from "@/lib/types";

const AGENT_ICONS: Record<AgentName, typeof Play> = {
  trend: TrendingUp,
  planner: ClipboardList,
  research: Search,
  competitor: Users,
  script: FileText,
  seo: Tag,
  voice: Mic,
  video: MonitorPlay,
  tts: AudioLines,
  footage: Film,
  render: Sparkles,
  thumbnail: ImageIcon,
  quality: ShieldCheck,
  upload: Upload,
};

export function ProjectView({ projectId }: { projectId: string }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [activeRunId, setActiveRunId] = useState<string | null>(null);
  // Bumped on in-place retry so the board (keyed on runId) remounts and
  // re-subscribes — a retry reuses the same run id, so the id alone won't.
  const [boardNonce, setBoardNonce] = useState(0);

  const projectQuery = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => getProject(projectId),
  });
  const statsQuery = useQuery({
    queryKey: ["project-stats", projectId],
    queryFn: () => getProjectStats(projectId),
  });
  const runsQuery = useQuery({
    queryKey: ["runs", projectId],
    queryFn: () => listProjectRuns(projectId, 20),
  });
  const runDetailQuery = useQuery({
    queryKey: ["run", activeRunId],
    queryFn: () => getRun(activeRunId as string),
    enabled: activeRunId !== null,
  });

  const invalidateProject = () => {
    queryClient.invalidateQueries({ queryKey: ["project", projectId] });
    queryClient.invalidateQueries({ queryKey: ["project-stats", projectId] });
    queryClient.invalidateQueries({ queryKey: ["runs", projectId] });
  };

  const generateMutation = useMutation({
    mutationFn: () => createRun(projectId),
    onSuccess: (run) => {
      setActiveRunId(run.id);
      invalidateProject();
      toast.success("Run started — watching the pipeline");
    },
    onError: (e) => toast.error(e instanceof Error ? e.message : String(e)),
  });

  const rerunMutation = useMutation({
    mutationFn: rerun,
    onSuccess: (run) => {
      setActiveRunId(run.id);
      invalidateProject();
      toast.success("Rerun started");
    },
    onError: (e) => toast.error(e instanceof Error ? e.message : String(e)),
  });

  const cancelMutation = useMutation({
    mutationFn: cancelRun,
    onSuccess: () => {
      invalidateProject();
      toast.success("Cancellation requested");
    },
    onError: (e) => toast.error(e instanceof Error ? e.message : String(e)),
  });

  const retryMutation = useMutation({
    mutationFn: ({ runId, agent }: { runId: string; agent: AgentName }) =>
      retryAgent(runId, agent),
    onSuccess: (run) => {
      setActiveRunId(run.id);
      setBoardNonce((n) => n + 1);
      invalidateProject();
      // Retry reuses the run id, so the detail query key is unchanged — refetch
      // it explicitly to reflect the reset (dropped stages, status → pending).
      queryClient.invalidateQueries({ queryKey: ["run", run.id] });
      queryClient.invalidateQueries({ queryKey: ["run-manifest", run.id] });
      toast.success("Regenerating from that stage");
    },
    onError: (e) => toast.error(e instanceof Error ? e.message : String(e)),
  });

  const deleteMutation = useMutation({
    mutationFn: () => deleteProject(projectId),
    onSuccess: () => {
      toast.success("Project deleted");
      router.push("/");
    },
    onError: (e) => toast.error(e instanceof Error ? e.message : String(e)),
  });

  const onTerminal = (status: RunStatus) => {
    invalidateProject();
    const runId = runDetailQuery.data?.id;
    if (runId) queryClient.invalidateQueries({ queryKey: ["run", runId] });
    if (status === "completed") toast.success("Pipeline finished");
    else toast.error("Pipeline failed");
  };

  const retryFailed = async (run: Run) => {
    try {
      const detail = await getRun(run.id);
      const failed = detail.results.find((r) => r.status === "failed");
      if (!failed) {
        toast.error("No failed agent to retry");
        return;
      }
      retryMutation.mutate({ runId: run.id, agent: failed.agent });
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e));
    }
  };

  // Regenerate a specific stage of the active run (drops it + everything after,
  // then resumes). Shares the retry mutation, so the board remounts too.
  const onRegenerate = (agent: AgentName) => {
    if (!activeRunId) return;
    retryMutation.mutate({ runId: activeRunId, agent });
  };

  const mutating =
    rerunMutation.isPending || cancelMutation.isPending || retryMutation.isPending;

  const project = projectQuery.data;
  if (projectQuery.isLoading || !project) {
    return (
      <div className="mx-auto w-full max-w-6xl space-y-4">
        <Skeleton className="h-8 w-1/3" />
        <Skeleton className="h-24 w-full" />
        <Skeleton className="h-[360px] w-full" />
      </div>
    );
  }

  const activeRun = runDetailQuery.data ?? null;
  const run = activeRun;

  return (
    <div className="mx-auto w-full max-w-6xl space-y-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Button asChild variant="ghost" size="icon" className="-ml-1 text-muted-foreground">
            <Link href="/" aria-label="Back to dashboard">
              <ArrowLeft />
            </Link>
          </Button>
          <div>
            <h1 className="text-gradient text-2xl font-bold leading-tight">{project.name}</h1>
            <p className="text-sm text-muted-foreground">
              {project.niche} · {project.length_minutes} min · {project.style} · {project.language}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Button
            variant="ghost"
            size="icon"
            aria-label="Delete project"
            className="text-muted-foreground hover:text-red-300"
            onClick={() => {
              if (confirm(`Delete project "${project.name}" and all its runs?`)) {
                deleteMutation.mutate();
              }
            }}
          >
            <Trash2 />
          </Button>
          <Button
            onClick={() => generateMutation.mutate()}
            disabled={generateMutation.isPending || run?.status === "running"}
            className="rounded-xl bg-gradient-to-r from-emerald-500 to-teal-500 shadow-lg shadow-emerald-600/25 hover:shadow-emerald-500/40 hover:brightness-110"
          >
            {generateMutation.isPending ? <RefreshCw className="animate-spin" /> : <Play />}
            {generateMutation.isPending ? "Generating…" : "Generate"}
          </Button>
        </div>
      </div>

      <ReadinessPanel compact />

      {statsQuery.data && <StatsRow stats={statsQuery.data} />}

      {run ? (
        <>
          <PipelineBoard
            key={`${run.id}:${boardNonce}`}
            runId={run.id}
            onTerminal={onTerminal}
          />
          {(run.status === "failed" || run.status === "cancelled") && (
            <RunDiagnostics
              run={run}
              results={run.results}
              onRegenerate={onRegenerate}
              onRerun={() => rerunMutation.mutate(run.id)}
              busy={mutating}
            />
          )}
          {run.status === "completed" && <RunManifestPanel runId={run.id} />}
          <RunResults
            results={run.results}
            run={run}
            onRegenerate={onRegenerate}
            busy={mutating}
          />
        </>
      ) : (
        <Card className="rounded-2xl border-white/10 bg-card/60 backdrop-blur">
          <CardHeader className="items-center pb-2 text-center">
            <CardTitle>Ready to go</CardTitle>
            <CardDescription>
              Press <strong className="text-white">Generate</strong> to run the 14-agent pipeline
              and watch it light up.
            </CardDescription>
          </CardHeader>
        </Card>
      )}

      <RunsTable
        runs={runsQuery.data?.items ?? []}
        activeRunId={activeRunId}
        onSelect={setActiveRunId}
        onRerun={(runId) => rerunMutation.mutate(runId)}
        onRetry={retryFailed}
        onCancel={(runId) => cancelMutation.mutate(runId)}
        busy={mutating}
      />
    </div>
  );
}

const STAT_ITEMS: Array<{
  key: string;
  label: string;
  icon: typeof Play;
  accent: string;
  value: (s: {
    runs: number;
    completed_runs: number;
    failed_runs: number;
    total_cost_usd: number;
    cost_budget_usd: number;
    total_input_tokens: number;
    total_output_tokens: number;
  }) => string;
}> = [
  { key: "Runs", label: "Runs", icon: ListVideo, accent: "#2dd4bf", value: (s) => String(s.runs) },
  { key: "Completed", label: "Completed", icon: CheckCircle2, accent: "#34d399", value: (s) => String(s.completed_runs) },
  { key: "Failed", label: "Failed", icon: XCircle, accent: "#f87171", value: (s) => String(s.failed_runs) },
  {
    key: "Spend",
    label: "Spend",
    icon: DollarSign,
    accent: "#fbbf24",
    value: (s) => `$${s.total_cost_usd.toFixed(4)} / $${s.cost_budget_usd.toFixed(2)}`,
  },
  {
    key: "Tokens",
    label: "Tokens",
    icon: Coins,
    accent: "#38bdf8",
    value: (s) => (s.total_input_tokens + s.total_output_tokens).toLocaleString(),
  },
];

function StatsRow({ stats }: { stats: ProjectStats }) {
  return (
    <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 sm:gap-3 lg:grid-cols-5">
      {STAT_ITEMS.map((item) => {
        const Icon = item.icon;
        return (
          <div
            key={item.key}
            className="group relative overflow-hidden rounded-2xl border border-white/10 bg-card/60 px-4 py-3 backdrop-blur transition-colors hover:border-white/20"
          >
            <div
              className="pointer-events-none absolute -right-6 -top-6 size-16 rounded-full opacity-20 blur-2xl transition-opacity group-hover:opacity-40"
              style={{ background: item.accent }}
            />
            <div className="flex items-center gap-2">
              <Icon className="size-4" style={{ color: item.accent }} />
              <p className="text-[0.65rem] font-medium uppercase tracking-wider text-muted-foreground">
                {item.label}
              </p>
            </div>
            <p className="mt-1.5 truncate font-mono text-sm font-semibold text-white">
              {item.value(stats)}
            </p>
          </div>
        );
      })}
    </div>
  );
}

function RunManifestMeta({ runId, run }: { runId: string; run: Run }) {
  const manifestQuery = useQuery({
    queryKey: ["run-manifest", runId],
    queryFn: () => getRunManifest(runId),
    enabled: run.status === "completed",
  });
  const manifest = manifestQuery.data;
  if (!manifest) return null;
  const cost = `$${manifest.cost.estimated_usd.toFixed(2)}`;
  const res =
    manifest.video.width && manifest.video.height
      ? `${manifest.video.width}×${manifest.video.height}`
      : "";
  const bits = [
    cost,
    manifest.providers.tts,
    manifest.providers.footage,
    res,
  ].filter(Boolean);
  return (
    <span
      className="mt-1 flex flex-wrap items-center gap-x-1.5 gap-y-0.5 font-mono text-[0.7rem] text-muted-foreground"
      data-testid="run-manifest-meta"
    >
      {bits.join(" · ")}
      <span
        className={`ml-1 rounded px-1 py-px text-[0.6rem] font-semibold uppercase tracking-wide ${
          manifest.mode === "premium"
            ? "bg-amber-500/15 text-amber-600 dark:text-amber-300"
            : "bg-emerald-500/15 text-emerald-600 dark:text-emerald-300"
        }`}
      >
        {manifest.mode}
      </span>
    </span>
  );
}

function RunsTable({
  runs,
  activeRunId,
  onSelect,
  onRerun,
  onRetry,
  onCancel,
  busy,
}: {
  runs: Run[];
  activeRunId: string | null;
  onSelect: (runId: string) => void;
  onRerun: (runId: string) => void;
  onRetry: (run: Run) => void;
  onCancel: (runId: string) => void;
  busy: boolean;
}) {
  return (
    <Card className="rounded-2xl border-white/10 bg-card/60 backdrop-blur">
      <CardHeader>
        <CardTitle>Run history</CardTitle>
        <CardDescription>
          Every pipeline attempt for this project. Rerun restarts from the first agent; retry
          resumes from the failed agent.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-2">
        {runs.length === 0 && <p className="text-sm text-muted-foreground">No runs yet.</p>}
        {runs.map((run) => {
          const isActive = run.id === activeRunId;
          const inFlight = run.status === "pending" || run.status === "running";
          return (
            <div
              key={run.id}
              className={`group flex flex-wrap items-center gap-3 rounded-xl border px-3 py-2.5 transition-all ${
                isActive
                  ? "border-emerald-400/50 bg-emerald-500/[0.07] shadow-lg shadow-emerald-500/10"
                  : "border-white/10 bg-white/[0.02] hover:border-white/20 hover:bg-white/[0.04]"
              }`}
            >
              <span
                className={`size-2 shrink-0 rounded-full ${
                  run.status === "completed"
                    ? "bg-emerald-400 shadow-[0_0_8px_oklch(0.72_0.19_160)]"
                    : run.status === "failed"
                      ? "bg-red-400 shadow-[0_0_8px_oklch(0.65_0.2_25)]"
                      : run.status === "cancelled"
                        ? "bg-amber-400"
                        : "bg-sky-400 animate-pulse shadow-[0_0_8px_oklch(0.7_0.16_220)]"
                }`}
              />
              <button
                type="button"
                onClick={() => onSelect(run.id)}
                className="min-w-0 flex-1 text-left"
                aria-label={`View run ${run.id}`}
              >
                <span className={`flex items-center gap-2 ${isActive ? "text-white" : ""}`}>
                  <Badge className={STATUS_BADGE_STYLES[run.status]}>{run.status}</Badge>
                  <span className="truncate font-mono text-xs text-muted-foreground">
                    {run.id.slice(0, 8)}
                  </span>
                  {run.version > 1 && (
                    <span className="text-xs text-muted-foreground">v{run.version}</span>
                  )}
                </span>
                <span className="mt-0.5 block text-xs text-muted-foreground">
                  {new Date(run.created_at).toLocaleString()}
                  {run.error ? ` · ${run.error.slice(0, 60)}` : ""}
                </span>
                <RunManifestMeta runId={run.id} run={run} />
              </button>
              <div className="flex items-center gap-1.5">
                {inFlight ? (
                  <Button
                    variant="outline"
                    size="sm"
                    className="rounded-lg border-white/10 bg-white/[0.03]"
                    disabled={busy}
                    onClick={() => onCancel(run.id)}
                  >
                    <XCircle />
                    <span className="hidden sm:inline">Cancel</span>
                  </Button>
                ) : (
                  <>
                    <Button
                      variant="outline"
                      size="sm"
                      className="rounded-lg border-white/10 bg-white/[0.03]"
                      disabled={busy}
                      onClick={() => onRerun(run.id)}
                    >
                      <RotateCcw />
                      <span className="hidden sm:inline">Rerun</span>
                    </Button>
                    {run.status === "failed" && (
                      <Button
                        variant="outline"
                        size="sm"
                        className="rounded-lg border-white/10 bg-white/[0.03]"
                        disabled={busy}
                        onClick={() => onRetry(run)}
                      >
                        Retry
                      </Button>
                    )}
                  </>
                )}
              </div>
            </div>
          );
        })}
      </CardContent>
    </Card>
  );
}

function RunResults({
  results,
  run,
  onRegenerate,
  busy = false,
}: {
  results: AgentResult[];
  run?: Run | null;
  onRegenerate?: (agent: AgentName) => void;
  busy?: boolean;
}) {
  // A regenerate re-runs the pipeline from a stage; the backend rejects it while
  // a run is still in flight, so only offer it on a settled run.
  const canRegen =
    !!onRegenerate && !!run && run.status !== "pending" && run.status !== "running";
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2">
        <h2 className="text-sm font-semibold tracking-wide text-muted-foreground uppercase">
          Agent outputs
        </h2>
        <span className="h-px flex-1 bg-white/5" />
      </div>
      {results.length === 0 && (
        <p className="text-sm text-muted-foreground">No results yet — agents are working.</p>
      )}
      {results.map((result) => {
        const Icon = AGENT_ICONS[result.agent];
        const accent = AGENT_ACCENTS[result.agent];
        return (
          <Card
            key={`${result.agent}-${result.created_at}`}
            className="relative overflow-hidden rounded-2xl border-white/10 bg-card/60 backdrop-blur"
          >
            <div
              className="pointer-events-none absolute inset-y-0 left-0 w-0.5 transition-all"
              style={{
                background: accent,
                boxShadow: `0 0 16px ${accent}66`,
              }}
            />
            <CardHeader className="py-3.5">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2.5">
                  <span
                    className="flex size-7 items-center justify-center rounded-lg ring-1 ring-white/10"
                    style={{
                      background: `color-mix(in oklab, ${accent} 16%, transparent)`,
                      color: accent,
                    }}
                  >
                    <Icon className="size-4" />
                  </span>
                  <CardTitle className="text-sm">{AGENT_META[result.agent].role}</CardTitle>
                </div>
                <div className="flex items-center gap-1.5">
                  {canRegen && (
                    <Button
                      variant="ghost"
                      size="xs"
                      disabled={busy}
                      className="text-muted-foreground hover:text-white"
                      onClick={() => onRegenerate?.(result.agent)}
                      title={`Drop ${AGENT_META[result.agent].role} and every stage after it, then re-run from here`}
                    >
                      <Sparkles className="size-3" />
                      <span className="hidden sm:inline">Regenerate</span>
                    </Button>
                  )}
                  <Badge
                    variant={result.status === "completed" ? "default" : "destructive"}
                    className="bg-white/5 text-muted-foreground capitalize"
                  >
                    {result.status}
                  </Badge>
                </div>
              </div>
            </CardHeader>
            {result.error && (
              <CardContent className="py-2 pt-0">
                <p className="font-mono text-sm text-red-300">{result.error}</p>
              </CardContent>
            )}
            {result.output && (
              <CardContent className="py-2 pt-0">
                <AgentResultView result={result} />
              </CardContent>
            )}
          </Card>
        );
      })}
    </div>
  );
}