// TypeScript mirrors of the backend Pydantic models and shared JSON Schemas.

export type RunStatus = "pending" | "running" | "completed" | "failed" | "cancelled";

/** The signed-in browser user (from GET /auth/me). */
export interface User {
  id: string;
  email: string;
  name: string | null;
  avatar_url: string | null;
  is_admin: boolean;
}


export type EventType =
  | "run_started"
  | "agent_started"
  | "agent_progress"
  | "agent_completed"
  | "agent_failed"
  | "run_completed"
  | "run_failed";

export type AgentName =
  | "trend"
  | "planner"
  | "research"
  | "competitor"
  | "script"
  | "seo"
  | "voice"
  | "video"
  | "tts"
  | "footage"
  | "render"
  | "thumbnail"
  | "quality"
  | "upload";

export type AgentStatus = "pending" | "running" | "completed" | "failed" | "cancelled";

export type ContentStyle =
  | "educational"
  | "storytelling"
  | "listicle"
  | "vlog"
  | "documentary"
  | "tutorial"
  | "opinion";

export const STYLES: ContentStyle[] = [
  "educational",
  "storytelling",
  "listicle",
  "vlog",
  "documentary",
  "tutorial",
  "opinion",
];

export const LENGTH_OPTIONS = [5, 8, 10, 12, 15, 20, 30];

export const LANGUAGE_OPTIONS = ["English", "Hindi", "Spanish", "Portuguese", "French", "German", "Japanese"];

export interface ProjectConfig {
  name: string;
  niche: string;
  length_minutes: number;
  style: ContentStyle;
  audience: string;
  language: string;
  upload_time: string;
}

export interface Project extends ProjectConfig {
  id: string;
  created_at: string;
}

export interface Run {
  id: string;
  project_id: string;
  status: RunStatus;
  error: string | null;
  parent_run_id: string | null;
  version: number;
  created_at: string;
  completed_at: string | null;
}

export interface AgentResult {
  agent: AgentName;
  status: AgentStatus;
  contract_version: number;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  output: AgentOutput | null;
  error: string | null;
  created_at: string;
  progress?: number;
}

// Per-agent output contracts, mirroring backend/app/pipeline/base.py AGENT_OUTPUTS.

export interface TrendItem {
  title: string;
  reason: string;
}

export interface TrendOutput {
  trends: TrendItem[];
  angle: string;
  score: number;
}

export interface Fact {
  claim: string;
  source: string;
}

export interface PlannerQuery {
  query: string;
  rationale: string;
  source: "web" | "youtube";
  priority: number;
}

export interface PlannerOutput {
  focus: string;
  queries: PlannerQuery[];
}

export interface ClaimEvidence {
  source: string;
  url: string;
  published_at: string;
  excerpt: string;
  quality: number;
}

export interface VerifiedClaim {
  claim: string;
  evidence: ClaimEvidence[];
  confidence: number;
  verified: boolean;
  reasons: string[];
}

export interface ResearchOutput {
  facts: Fact[];
  claims: VerifiedClaim[];
  summary: string;
}

export interface CompetitorVideo {
  title: string;
  channel: string;
  strengths: string[];
  weaknesses: string[];
}

export interface CompetitorOutput {
  videos: CompetitorVideo[];
  differentiator: string;
}

export interface ScriptSection {
  heading: string;
  body: string;
}

export interface ScriptOutput {
  title: string;
  sections: ScriptSection[];
  hook: string;
  cta: string;
}

export interface SeoOutput {
  title: string;
  description: string;
  tags: string[];
  keywords: string[];
  category: string;
}

export interface VoiceLine {
  text: string;
  speaker: string;
  tone: string;
}

export interface VoiceOutput {
  lines: VoiceLine[];
  narrator_style: string;
}

export interface Scene {
  description: string;
  duration_s: number;
  visuals: string[];
}

export interface VideoOutput {
  scenes: Scene[];
  total_duration_s: number;
}

export interface ThumbnailOutput {
  title_text: string;
  style: string;
  colors: string[];
  composition: string;
  image_url: string | null;
  source: "video-frame" | "gradient" | "concept";
  frame_time_s: number | null;
  quadrant: "tl" | "tr" | "bl" | "br" | null;
  width: number;
  height: number;
}

export interface TtsSegment {
  index: number;
  text: string;
  start_s: number;
  end_s: number;
}

export interface TtsOutput {
  audio_url: string | null;
  duration_s: number;
  voice: string;
  source: "elevenlabs" | "edge-tts" | "synthetic";
  segments: TtsSegment[];
}

export interface FootageClip {
  index: number;
  url: string | null;
  source: "pexels" | "generated";
  duration_s: number;
  description: string;
}

export interface FootageOutput {
  clips: FootageClip[];
  total_duration_s: number;
}

export interface RenderOutput {
  video_url: string | null;
  duration_s: number;
  width: number;
  height: number;
  captions: boolean;
  fps: number;
  captions_url: string | null;
}

export interface QualityDimension {
  name: string;
  score: number;
  note?: string;
}

export interface QualityDegradation {
  component: "Voice" | "Visual" | string;
  provider: string;
  reason: string;
}

export interface QualityOutput {
  dimensions: QualityDimension[];
  score: number;
  decision: "approve" | "revise" | "regenerate";
  issues: string[];
  fixes: string[];
  approved: boolean;
  degradation: QualityDegradation[];
}

export interface UploadOutput {
  title: string;
  description: string;
  scheduled_time: string;
  visibility: string;
  video_url: string | null;
  // Real-mode upload result (V3). "prepared" = draft metadata only (mock,
  // disabled, or degraded); "uploaded" = published to YouTube.
  status?: "prepared" | "uploaded" | string;
  video_id?: string | null;
  studio_url?: string | null;
}

export type AgentOutput =
  | TrendOutput
  | PlannerOutput
  | ResearchOutput
  | CompetitorOutput
  | ScriptOutput
  | SeoOutput
  | VoiceOutput
  | VideoOutput
  | TtsOutput
  | FootageOutput
  | RenderOutput
  | ThumbnailOutput
  | QualityOutput
  | UploadOutput;

export interface RunDetail extends Run {
  results: AgentResult[];
  total_cost_usd: number;
  total_input_tokens: number;
  total_output_tokens: number;
  manifest_url: string | null;
}

export interface RunManifestYouTube {
  status: string;
  url: string | null;
  video_id: string | null;
  visibility: string | null;
}

export interface RunManifest {
  schema_version: number;
  run_id: string;
  generated_at: string;
  mode: "premium" | "free";
  providers: {
    llm: string;
    research: string;
    tts: string;
    footage: string;
    render: string;
    thumbnail: string;
    upload: string;
  };
  video: {
    width: number | null;
    height: number | null;
    fps: number | null;
    duration_s: number | null;
    captions_burned: boolean;
  };
  captions_url: string | null;
  thumbnail_url: string | null;
  youtube: RunManifestYouTube;
  cost: { estimated_usd: number; currency: string };
  degradation: QualityDegradation[];
}

// Redacted mirror of backend Readiness (schemas.py). Booleans/enums only —
// never carries a secret value, just whether each provider is configured.
export interface Readiness {
  mock: boolean;
  llm_provider?: string;
  gemini: boolean;
  gemini_model: string;
  gemini_model_strong: string;
  openai?: boolean;
  openai_model?: string;
  groq?: boolean;
  groq_model?: string;
  llm_ready?: boolean;
  elevenlabs: boolean;
  edge_tts: boolean;
  voice_ready: boolean;
  pexels: boolean;
  avatar_enabled: boolean;
  avatar_provider: string;
  avatar_ready: boolean;
  footage_ready: boolean;
  video_orientation?: string;
  bg_music_enabled?: boolean;
  stt_provider?: string;
  youtube_upload_enabled: boolean;
  youtube_ready: boolean;
  youtube_privacy_status: string;
  can_upload: boolean;
  quality_approve_threshold: number;
  quality_revise_threshold: number;
  cost_budget_usd: number;
  render_width: number;
  render_height: number;
}

export interface ProjectStats {
  project_id: string;
  runs: number;
  completed_runs: number;
  failed_runs: number;
  cancelled_runs: number;
  total_cost_usd: number;
  total_input_tokens: number;
  total_output_tokens: number;
  cost_budget_usd: number;
}

export interface ProjectDetail extends Project {
  runs: Run[];
}

export interface RunEvent {
  type: EventType;
  run_id: string;
  agent: AgentName | null;
  status: RunStatus;
  error: string | null;
  output: Record<string, unknown> | null;
  progress: number | null;
  timestamp: string;
}

export interface Paginated<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface ApiKey {
  id: string;
  name: string;
  prefix: string;
  created_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
}

export interface ApiKeyCreated extends ApiKey {
  raw_key: string;
}