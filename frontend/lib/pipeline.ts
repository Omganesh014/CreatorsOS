import type { AgentName, AgentStatus } from "./types";

export const AGENT_ORDER: AgentName[] = [
  "trend",
  "planner",
  "research",
  "competitor",
  "script",
  "seo",
  "voice",
  "video",
  "thumbnail",
  "quality",
  "upload",
];

export interface AgentMeta {
  id: AgentName;
  role: string;
  description: string;
}

export const AGENT_META: Record<AgentName, AgentMeta> = {
  trend: {
    id: "trend",
    role: "Trend",
    description: "Find the winning angle",
  },
  planner: {
    id: "planner",
    role: "Planner",
    description: "Plan the research queries",
  },
  research: {
    id: "research",
    role: "Research",
    description: "Gather facts & sources",
  },
  competitor: {
    id: "competitor",
    role: "Competitor",
    description: "Differentiate from rivals",
  },
  script: {
    id: "script",
    role: "Script",
    description: "Draft the video script",
  },
  seo: {
    id: "seo",
    role: "SEO",
    description: "Title, tags & keywords",
  },
  voice: {
    id: "voice",
    role: "Voice",
    description: "Narration lines & tone",
  },
  video: {
    id: "video",
    role: "Video",
    description: "Scene plan & visuals",
  },
  thumbnail: {
    id: "thumbnail",
    role: "Thumbnail",
    description: "Hook image & text",
  },
  quality: {
    id: "quality",
    role: "Quality",
    description: "Review & approve",
  },
  upload: {
    id: "upload",
    role: "Upload",
    description: "Title, schedule & visibility",
  },
};

export const PIPELINE_EDGES: Array<[AgentName, AgentName]> = [
  ["trend", "planner"],
  ["planner", "research"],
  ["research", "competitor"],
  ["competitor", "script"],
  ["script", "seo"],
  ["seo", "voice"],
  ["voice", "video"],
  ["video", "thumbnail"],
  ["thumbnail", "quality"],
  ["quality", "upload"],
];

// Snake layout: row 0 left→right, row 1 right→left.
const X_START = 0;
const X_GAP = 140;
const ROW_0_Y = 0;
const ROW_1_Y = 150;
const TOP_ROW: AgentName[] = ["trend", "planner", "research", "competitor", "script", "seo"];
const BOTTOM_ROW: AgentName[] = ["upload", "quality", "thumbnail", "video", "voice"];

export function isTopRow(name: AgentName): boolean {
  return TOP_ROW.includes(name);
}

export function nodePosition(name: AgentName): { x: number; y: number } {
  if (TOP_ROW.includes(name)) {
    return { x: X_START + TOP_ROW.indexOf(name) * X_GAP, y: ROW_0_Y };
  }
  return { x: X_START + BOTTOM_ROW.indexOf(name) * X_GAP, y: ROW_1_Y };
}

// Tailwind classes keyed by status — safer with hot module reload than dynamic strings.
export const STATUS_NODE_STYLES: Record<AgentStatus, string> = {
  pending: "border-border bg-card text-muted-foreground",
  running: "border-sky-400 bg-sky-500/10 text-sky-700 dark:text-sky-300",
  completed: "border-emerald-400 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300",
  failed: "border-red-400 bg-red-500/10 text-red-700 dark:text-red-300",
  cancelled:
    "border-amber-400 bg-amber-500/10 text-amber-700 dark:text-amber-300",
};

export const STATUS_BADGE_STYLES: Record<AgentStatus, string> = {
  pending: "bg-muted text-muted-foreground",
  running:
    "bg-sky-500/15 text-sky-700 dark:text-sky-300",
  completed: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300",
  failed: "bg-red-500/15 text-red-700 dark:text-red-300",
  cancelled: "bg-amber-500/15 text-amber-700 dark:text-amber-300",
};