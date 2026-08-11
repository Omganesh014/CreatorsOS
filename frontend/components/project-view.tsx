"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Play, RotateCcw, RefreshCw, Trash2, XCircle } from "lucide-react";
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
import {
  cancelRun,
  createRun,
  deleteProject,
  getProject,
  getProjectStats,
  getRun,
  listProjectRuns,
  rerun,
  retryAgent,
} from "@/lib/api";
import { AGENT_META, STATUS_BADGE_STYLES } from "@/lib/pipeline";
import type { AgentName, AgentResult, Run, RunStatus } from "@/lib/types";

export function ProjectView({ projectId }: { projectId: string }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [activeRunId, setActiveRunId] = useState<string | null>(null);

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
      invalidateProject();
      toast.success("Retrying failed agent");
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

  const project = projectQuery.data;
  if (projectQuery.isLoading || !project) {
    return (
      <div className="mx-auto w-full max-w-5xl space-y-4">
        <Skeleton className="h-8 w-1/3" />
        <Skeleton className="h-24 w-full" />
        <Skeleton className="h-[340px] w-full" />
      </div>
    );
  }

  const activeRun = runDetailQuery.data ?? null;
  const run = activeRun;

  return (
    <div className="mx-auto w-full max-w-5xl space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Button asChild variant="ghost" size="icon" className="-ml-1">
            <Link href="/" aria-label="Back to dashboard">
              <ArrowLeft />
            </Link>
          </Button>
          <div>
            <h1 className="text-2xl font-bold leading-tight">{project.name}</h1>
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
          >
            {generateMutation.isPending ? <RefreshCw className="animate-spin" /> : <Play />}
            {generateMutation.isPending ? "Generating…" : "Generate"}
          </Button>
        </div>
      </div>

      {statsQuery.data && <StatsRow stats={statsQuery.data} />}

      {run ? (
        <>
          <PipelineBoard runId={run.id} onTerminal={onTerminal} />
          <RunResults results={run.results} />
        </>
      ) : (
        <Card>
          <CardHeader>
            <CardTitle>Ready to go</CardTitle>
            <CardDescription>
              Press <strong>Generate</strong> to run the 10-agent pipeline and watch it light up.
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
        busy={rerunMutation.isPending || cancelMutation.isPending || retryMutation.isPending}
      />
    </div>
  );
}

function StatsRow({ stats }: { stats: { runs: number; completed_runs: number; failed_runs: number; total_cost_usd: number; cost_budget_usd: number; total_input_tokens: number; total_output_tokens: number } }) {
  const items: Array<[string, string]> = [
    ["Runs", String(stats.runs)],
    ["Completed", String(stats.completed_runs)],
    ["Failed", String(stats.failed_runs)],
    [
      "Spend",
      `$${stats.total_cost_usd.toFixed(4)} / $${stats.cost_budget_usd.toFixed(2)}`,
    ],
    ["Tokens", (stats.total_input_tokens + stats.total_output_tokens).toLocaleString()],
  ];
  return (
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5">
      {items.map(([label, value]) => (
        <div key={label} className="rounded-lg border bg-card px-3 py-2">
          <p className="text-[0.65rem] font-medium uppercase tracking-wide text-muted-foreground">
            {label}
          </p>
          <p className="truncate font-mono text-sm font-medium">{value}</p>
        </div>
      ))}
    </div>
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
    <Card>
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
              className={`flex flex-wrap items-center gap-3 rounded-lg border bg-card px-3 py-2 ${isActive ? "border-primary/60" : ""}`}
            >
              <button
                type="button"
                onClick={() => onSelect(run.id)}
                className="min-w-0 flex-1 text-left"
                aria-label={`View run ${run.id}`}
              >
                <span className={`flex items-center gap-2 ${isActive ? "text-primary" : ""}`}>
                  <Badge className={STATUS_BADGE_STYLES[run.status]}>{run.status}</Badge>
                  <span className="truncate font-mono text-xs">{run.id.slice(0, 8)}</span>
                  {run.version > 1 && (
                    <span className="text-xs text-muted-foreground">v{run.version}</span>
                  )}
                </span>
                <span className="mt-0.5 block text-xs text-muted-foreground">
                  {new Date(run.created_at).toLocaleString()}
                  {run.error ? ` · ${run.error.slice(0, 60)}` : ""}
                </span>
              </button>
              <div className="flex items-center gap-1.5">
                {inFlight ? (
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={busy}
                    onClick={() => onCancel(run.id)}
                  >
                    <XCircle />
                    Cancel
                  </Button>
                ) : (
                  <>
                    <Button variant="outline" size="sm" disabled={busy} onClick={() => onRerun(run.id)}>
                      <RotateCcw />
                      Rerun
                    </Button>
                    {run.status === "failed" && (
                      <Button variant="outline" size="sm" disabled={busy} onClick={() => onRetry(run)}>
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

function RunResults({ results }: { results: AgentResult[] }) {
  return (
    <div className="space-y-2">
      <h2 className="text-sm font-semibold text-muted-foreground">Agent outputs</h2>
      {results.length === 0 && (
        <p className="text-sm text-muted-foreground">No results yet — agents are working.</p>
      )}
      {results.map((result) => (
        <Card key={`${result.agent}-${result.created_at}`}>
          <CardHeader className="py-3">
            <div className="flex items-center justify-between">
              <CardTitle className="text-sm capitalize">{AGENT_META[result.agent].role}</CardTitle>
              <Badge
                variant={result.status === "completed" ? "default" : "destructive"}
                className="capitalize"
              >
                {result.status}
              </Badge>
            </div>
          </CardHeader>
          {result.error && (
            <CardContent className="py-2 pt-0">
              <p className="font-mono text-sm text-destructive">{result.error}</p>
            </CardContent>
          )}
          {result.output && (
            <CardContent className="py-2 pt-0">
              <AgentResultView result={result} />
            </CardContent>
          )}
        </Card>
      ))}
    </div>
  );
}