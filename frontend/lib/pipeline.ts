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
  "tts",
  "footage",
  "render",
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
  tts: {
    id: "tts",
    role: "TTS",
    description: "Narration audio",
  },
  footage: {
    id: "footage",
    role: "Footage",
    description: "B-Roll & scene clips",
  },
  render: {
    id: "render",
    role: "Render",
    description: "Assemble final MP4",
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
  ["video", "tts"],
  ["tts", "footage"],
  ["footage", "render"],
  ["render", "thumbnail"],
  ["thumbnail", "quality"],
  ["quality", "upload"],
];

// Snake layout: row 0 left→right, row 1 right→left.
const X_START = 0;
const X_GAP = 160;
const ROW_0_Y = 0;
const ROW_1_Y = 150;
const TOP_ROW: AgentName[] = ["trend", "planner", "research", "competitor", "script", "seo", "voice"];
const BOTTOM_ROW: AgentName[] = ["upload", "quality", "thumbnail", "render", "footage", "tts", "video"];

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
  pending: "border-white/10 bg-white/[0.03] text-muted-foreground",
  running: "border-sky-400/70 bg-sky-500/10 text-sky-200",
  completed: "border-emerald-400/60 bg-emerald-500/10 text-emerald-200",
  failed: "border-red-400/60 bg-red-500/10 text-red-200",
  cancelled: "border-amber-400/60 bg-amber-500/10 text-amber-200",
};

export const STATUS_BADGE_STYLES: Record<AgentStatus, string> = {
  pending: "bg-white/5 text-muted-foreground",
  running: "bg-sky-500/15 text-sky-300",
  completed: "bg-emerald-500/15 text-emerald-300",
  failed: "bg-red-500/15 text-red-300",
  cancelled: "bg-amber-500/15 text-amber-300",
};

// Per-agent accent colour — used for node dots, edge tints and result cards.
export const AGENT_ACCENTS: Record<AgentName, string> = {
  trend: "#f59e0b",
  planner: "#10b981",
  research: "#0ea5e9",
  competitor: "#f97316",
  script: "#eab308",
  seo: "#22c55e",
  voice: "#ec4899",
  video: "#06b6d4",
  tts: "#6366f1",
  footage: "#14b8a6",
  render: "#8b5cf6",
  thumbnail: "#ef4444",
  quality: "#84cc16",
  upload: "#a855f7",
};