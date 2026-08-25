"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Background,
  Controls,
  Handle,
  Position,
  ReactFlow,
  type Edge,
  type Node,
  type NodeProps,
} from "@xyflow/react";

import "@xyflow/react/dist/style.css";

import { Badge } from "@/components/ui/badge";

import { getRun, runEventsUrl, runWsUrl } from "@/lib/api";
import {
  AGENT_ACCENTS,
  AGENT_META,
  AGENT_ORDER,
  PIPELINE_EDGES,
  STATUS_BADGE_STYLES,
  STATUS_NODE_STYLES,
  isTopRow,
  nodePosition,
} from "@/lib/pipeline";
import type { AgentName, AgentOutput, AgentResult, AgentStatus, RunDetail, RunEvent } from "@/lib/types";

interface AgentNodeData extends Record<string, unknown> {
  name: AgentName;
  role: string;
  description: string;
  status: AgentStatus;
  leftToRight: boolean;
  progress?: number;
}

const STATUS_GLOW: Record<AgentStatus, string> = {
  pending: "",
  running: "0 0 18px oklch(0.7 0.16 220 / 0.5)",
  completed: "0 0 18px oklch(0.75 0.18 160 / 0.4)",
  failed: "0 0 18px oklch(0.7 0.2 25 / 0.4)",
  cancelled: "0 0 18px oklch(0.75 0.17 75 / 0.4)",
};

function AgentNode({ data }: NodeProps<Node<AgentNodeData>>) {
  const { name, role, description, status, leftToRight, progress } = data;
  const accent = AGENT_ACCENTS[name];
  const done = status === "completed";
  const isRunning = status === "running";
  return (
    <div
      className={`relative w-36 rounded-xl border-2 px-3 py-2 text-left transition-all duration-300 ${STATUS_NODE_STYLES[status]}`}
      style={{
        ...(done || isRunning ? { borderColor: accent } : {}),
        ...(STATUS_GLOW[status] ? { boxShadow: STATUS_GLOW[status] } : {}),
        ...(done || isRunning ? { background: `color-mix(in oklab, ${accent} 12%, transparent)` } : {}),
      }}
    >
      {isRunning && progress !== undefined && progress > 0 && (
        <div className="absolute inset-x-3 bottom-1.5 h-1 overflow-hidden rounded-full bg-white/10">
          <div
            className="h-full rounded-full transition-all duration-300"
            style={{ width: `${Math.min(100, Math.max(0, progress))}%`, background: accent }}
          />
        </div>
      )}
      {done && (
        <span
          className="pointer-events-none absolute inset-0 rounded-xl opacity-0 transition-opacity duration-300 hover:opacity-100"
          aria-hidden
        />
      )}
      <Handle
        type="target"
        position={leftToRight ? Position.Left : Position.Right}
        className="!size-2 !border-0"
        style={{ background: accent }}
      />
      <div className="flex items-center justify-between gap-1">
        <span className="text-sm font-semibold">{role}</span>
        <span
          className="size-2 shrink-0 rounded-full"
          style={{
            background: done || isRunning ? accent : "oklch(0.5 0.03 252)",
            boxShadow: done || isRunning ? `0 0 8px ${accent}` : "none",
          }}
        />
      </div>
      <p className="mt-0.5 text-[0.7rem] leading-tight text-muted-foreground">{description}</p>
      <Handle
        type="source"
        position={leftToRight ? Position.Right : Position.Left}
        className="!size-2 !border-0"
        style={{ background: accent }}
      />
    </div>
  );
}

const nodeTypes = { agent: AgentNode };

function statusFor(name: AgentName, results: AgentResult[]): AgentStatus {
  const result = results.find((r) => r.agent === name);
  if (result === undefined) return "pending";
  return result.status;
}

export function PipelineBoard({
  runId,
  onTerminal,
}: {
  runId: string;
  onTerminal?: (status: RunDetail["status"]) => void;
}) {
  const [results, setResults] = useState<AgentResult[]>([]);
  const [run, setRun] = useState<RunDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const terminalNotified = useRef(false);
  const pollRef = useRef<ReturnType<typeof setInterval> | undefined>(undefined);

  const applyEvent = useCallback((event: RunEvent) => {
    const agent = event.agent;
    if (event.type === "agent_started" && agent) {
      setResults((prev) => [
        ...prev.filter((r) => r.agent !== agent),
        {
          agent,
          status: "running",
          contract_version: 1,
          input_tokens: 0,
          output_tokens: 0,
          cost_usd: 0,
          output: null,
          error: null,
          created_at: event.timestamp,
          progress: 0,
        },
      ]);
    } else if (event.type === "agent_progress" && agent) {
      setResults((prev) =>
        prev.map((r) =>
          r.agent === agent ? { ...r, progress: event.progress ?? r.progress } : r,
        ),
      );
    } else if (event.type === "agent_completed" && agent) {
      setResults((prev) => [
        ...prev.filter((r) => r.agent !== agent),
        {
          agent,
          status: "completed",
          contract_version: 1,
          input_tokens: 0,
          output_tokens: 0,
          cost_usd: 0,
          output: event.output as AgentOutput | null,
          error: null,
          created_at: event.timestamp,
        },
      ]);
      setRun((prev) => (prev ? { ...prev, status: "running" } : prev));
    } else if (event.type === "agent_failed" && agent) {
      setResults((prev) => [
        ...prev.filter((r) => r.agent !== agent),
        {
          agent,
          status: "failed",
          contract_version: 1,
          input_tokens: 0,
          output_tokens: 0,
          cost_usd: 0,
          output: null,
          error: event.error,
          created_at: event.timestamp,
        },
      ]);
    } else if (event.type === "run_completed" || event.type === "run_failed") {
      setRun((prev) =>
        prev
          ? {
              ...prev,
              status:
                event.type === "run_completed" ? "completed" : (event.status ?? "failed"),
            }
          : prev,
      );
    }
  }, []);

  const notifyTerminal = useCallback(
    (status: RunDetail["status"]) => {
      if (
        !terminalNotified.current &&
        (status === "completed" || status === "failed" || status === "cancelled")
      ) {
        terminalNotified.current = true;
        onTerminal?.(status);
      }
    },
    [onTerminal],
  );

  useEffect(() => {
    let mounted = true;
    let socket: WebSocket | null = null;
    let source: EventSource | null = null;
    let sseFallback = false;
    const clearPoll = () => {
      if (pollRef.current) {
        clearInterval(pollRef.current);
        pollRef.current = undefined;
      }
    };

    const closeTransports = () => {
      socket?.close();
      source?.close();
    };

    const refresh = async () => {
      try {
        const detail = await getRun(runId);
        if (!mounted) return;
        setRun(detail);
        setResults(detail.results);
        notifyTerminal(detail.status);
        if (
          detail.status === "completed" ||
          detail.status === "failed" ||
          detail.status === "cancelled"
        ) {
          clearPoll();
          closeTransports();
        }
      } catch (e) {
        if (mounted) setError(e instanceof Error ? e.message : String(e));
      }
    };

    const handleEvent = (event: RunEvent) => {
      if (!mounted) return;
      applyEvent(event);
      if (event.type === "run_completed" || event.type === "run_failed") {
        notifyTerminal(
          event.type === "run_completed" ? "completed" : (event.status ?? "failed"),
        );
        clearPoll();
        closeTransports();
      }
    };

    const startSse = () => {
      if (sseFallback || !mounted) return;
      sseFallback = true;
      source = new EventSource(runEventsUrl(runId));
      source.onmessage = (message) => {
        try {
          handleEvent(JSON.parse(message.data) as RunEvent);
        } catch {
          // ignore malformed frames
        }
      };
      source.onerror = () => {
        // EventSource auto-reconnects; refresh() detects terminal runs and cleans up.
        refresh();
      };
    };

    const startWs = () => {
      socket = new WebSocket(runWsUrl(runId));
      socket.onmessage = (message) => {
        try {
          handleEvent(JSON.parse(message.data as string) as RunEvent);
        } catch {
          // ignore malformed frames
        }
      };
      socket.onerror = () => socket?.close();
      socket.onclose = () => {
        if (mounted && !terminalNotified.current) startSse();
      };
    };

    startWs();
    pollRef.current = setInterval(refresh, 2000);
    refresh();

    return () => {
      mounted = false;
      clearPoll();
      closeTransports();
      socket = null;
      source = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runId]);

  const nodes = useMemo<Node<AgentNodeData>[]>(() => {
    return AGENT_ORDER.map((name) => {
      const meta = AGENT_META[name];
      const { x, y } = nodePosition(name);
      const status = statusFor(name, results);
      const progress = results.find((r) => r.agent === name)?.progress;
      return {
        id: name,
        type: "agent",
        position: { x, y },
        data: {
          name,
          role: meta.role,
          description: meta.description,
          status,
          leftToRight: isTopRow(name),
          ...(status === "running" && progress !== undefined ? { progress } : {}),
        } satisfies AgentNodeData,
      };
    });
  }, [results]);

  const edges = useMemo<Edge[]>(
    () =>
      PIPELINE_EDGES.map(([source, target]) => ({
        id: `${source}-${target}`,
        source,
        target,
        type: "smoothstep",
        animated: true,
        style: {
          strokeWidth: 2.5,
          stroke: AGENT_ACCENTS[source],
          opacity: 0.85,
        },
      })),
    [],
  );

  if (error) {
    return (
      <div className="flex h-64 items-center justify-center rounded-xl border border-dashed border-red-400/30 bg-red-500/5 text-sm text-red-300">
        Failed to load run: {error}
      </div>
    );
  }

  const currentStatus = run?.status ?? "pending";
  const doneCount = results.filter((r) => r.status === "completed").length;
  const progress = Math.round((doneCount / AGENT_ORDER.length) * 100);

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <p className="text-sm text-muted-foreground">Pipeline status</p>
          <p className="text-lg font-semibold capitalize text-white">{currentStatus}</p>
        </div>
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2">
            <div className="h-1.5 w-24 overflow-hidden rounded-full bg-white/10 sm:w-28">
              <div
                className="h-full rounded-full bg-gradient-to-r from-emerald-500 via-teal-500 to-sky-400 transition-all duration-700"
                style={{ width: `${progress}%` }}
              />
            </div>
            <Badge className={STATUS_BADGE_STYLES[currentStatus as AgentStatus]}>
              {doneCount}/{AGENT_ORDER.length} agents
            </Badge>
          </div>
        </div>
      </div>

      <div className="gradient-ring rounded-2xl">
        <div className="h-[300px] w-full overflow-hidden rounded-2xl bg-[oklch(0.13_0.02_252_/_0.6)] sm:h-[380px] lg:h-[420px]">
          <ReactFlow
            nodes={nodes}
            edges={edges}
            nodeTypes={nodeTypes}
            fitView
            fitViewOptions={{ padding: 0.3 }}
            proOptions={{ hideAttribution: true }}
            nodesConnectable={false}
            nodesDraggable={false}
            deleteKeyCode={null}
          >
            <Background gap={28} size={1.2} color="oklch(1 0 0 / 0.08)" />
            <Controls showInteractive={false} position="bottom-right" />
          </ReactFlow>
        </div>
      </div>
    </div>
  );
}

// Refs/helpers lifted for effect clarity.