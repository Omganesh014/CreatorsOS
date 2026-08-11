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
}

function AgentNode({ data }: NodeProps<Node<AgentNodeData>>) {
  const { role, description, status, leftToRight } = data;
  return (
    <div
      className={`w-36 rounded-xl border-2 px-3 py-2 text-left shadow-sm backdrop-blur transition-colors ${STATUS_NODE_STYLES[status]}`}
    >
      <Handle
        type="target"
        position={leftToRight ? Position.Left : Position.Right}
        className="!size-2 !border-0 !bg-border"
      />
      <div className="flex items-center justify-between gap-1">
        <span className="text-sm font-semibold">{role}</span>
        <span
          className={`size-2 shrink-0 rounded-full ${status === "running" ? "animate-ping bg-sky-500" : status === "completed" ? "bg-emerald-500" : status === "failed" ? "bg-red-500" : status === "cancelled" ? "bg-amber-500" : "bg-muted-foreground/40"}`}
        />
      </div>
      <p className="mt-0.5 text-[0.7rem] leading-tight text-muted-foreground">{description}</p>
      <Handle
        type="source"
        position={leftToRight ? Position.Right : Position.Left}
        className="!size-2 !border-0 !bg-border"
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
      setResults((prev) => [...prev.filter((r) => r.agent !== agent)]);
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
      return {
        id: name,
        type: "agent",
        position: { x, y },
        data: {
          name,
          role: meta.role,
          description: meta.description,
          status: statusFor(name, results),
          leftToRight: isTopRow(name),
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
        style: { strokeWidth: 2 },
      })),
    [],
  );

  if (error) {
    return (
      <div className="flex h-64 items-center justify-center rounded-xl border border-dashed text-sm text-destructive">
        Failed to load run: {error}
      </div>
    );
  }

  const currentStatus = run?.status ?? "pending";

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <p className="text-sm text-muted-foreground">Pipeline status</p>
          <p className="text-lg font-semibold capitalize">{currentStatus}</p>
        </div>
        <Badge className={STATUS_BADGE_STYLES[currentStatus as AgentStatus]}>
          {results.filter((r) => r.status === "completed").length}/{AGENT_ORDER.length} agents done
        </Badge>
      </div>

      <div className="h-[340px] w-full overflow-hidden rounded-xl border bg-background">
        <ReactFlow
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          fitView
          fitViewOptions={{ padding: 0.25 }}
          proOptions={{ hideAttribution: true }}
          nodesConnectable={false}
          nodesDraggable={false}
          deleteKeyCode={null}
        >
          <Background gap={24} size={1} />
          <Controls showInteractive={false} />
        </ReactFlow>
      </div>
    </div>
  );
}

// Refs/helpers lifted for effect clarity.