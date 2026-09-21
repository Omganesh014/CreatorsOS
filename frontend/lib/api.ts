import type {
  ApiKey,
  ApiKeyCreated,
  Paginated,
  Project,
  ProjectConfig,
  ProjectDetail,
  ProjectStats,
  Readiness,
  Run,
  RunDetail,
  RunManifest,
  User,
} from "./types";

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

const KEY_STORAGE = "creatoros-api-key";
const KEY_EVENT = "creatoros:key-change";

// ---------------------------------------------------------------------------
// Media access: /media is protected, and <img>/<video> tags cannot send
// headers or cookies cross-origin reliably — so the auth provider fetches a
// short-lived signed token (GET /auth/media-token) once per session and we
// append it to artifact URLs here.
// ---------------------------------------------------------------------------
let mediaToken: string | null = null;

export function setMediaToken(token: string | null): void {
  mediaToken = token;
}

export function getApiKey(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(KEY_STORAGE);
}

export function setApiKey(key: string): void {
  window.localStorage.setItem(KEY_STORAGE, key);
  window.dispatchEvent(new Event(KEY_EVENT));
}

export function removeApiKey(): void {
  window.localStorage.removeItem(KEY_STORAGE);
  window.dispatchEvent(new Event(KEY_EVENT));
}

export function subscribeApiKey(cb: () => void): () => void {
  window.addEventListener("storage", cb);
  window.addEventListener(KEY_EVENT, cb);
  return () => {
    window.removeEventListener("storage", cb);
    window.removeEventListener(KEY_EVENT, cb);
  };
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const apiKey = getApiKey();
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (apiKey) headers["X-API-Key"] = apiKey;
  const res = await fetch(`${API_URL}${path}`, {
    // Cookie sessions are the primary browser credential (OAuth sign-in).
    credentials: "include",
    cache: "no-store",
    ...init,
    headers: { ...headers, ...(init?.headers ?? {}) },
  });
  if (!res.ok) {
    const body = await res.text();
    throw new Error(`API ${res.status} on ${path}: ${body}`);
  }
  return res.json() as Promise<T>;
}

export function listProjects(
  limit = 50,
  offset = 0,
  cookieHeader?: string,
): Promise<Paginated<Project>> {
  const headers: Record<string, string> = {};
  if (cookieHeader) headers["Cookie"] = cookieHeader;
  return request<Paginated<Project>>(`/projects?limit=${limit}&offset=${offset}`, { headers });
}

export function listProjectRuns(
  projectId: string,
  limit = 50,
  offset = 0,
  cookieHeader?: string,
): Promise<Paginated<Run>> {
  const headers: Record<string, string> = {};
  if (cookieHeader) headers["Cookie"] = cookieHeader;
  return request<Paginated<Run>>(
    `/projects/${projectId}/runs?limit=${limit}&offset=${offset}`,
    { headers },
  );
}

export function getProject(id: string, cookieHeader?: string): Promise<ProjectDetail> {
  const headers: Record<string, string> = {};
  if (cookieHeader) headers["Cookie"] = cookieHeader;
  return request<ProjectDetail>(`/projects/${id}`, { headers });
}

export function createProject(payload: ProjectConfig): Promise<Project> {
  return request<Project>("/projects", { method: "POST", body: JSON.stringify(payload) });
}

export function deleteProject(projectId: string): Promise<void> {
  return request<void>(`/projects/${projectId}`, { method: "DELETE" });
}

export function createRun(projectId: string, idempotencyKey?: string): Promise<Run> {
  const headers: Record<string, string> = {};
  if (idempotencyKey) headers["Idempotency-Key"] = idempotencyKey;
  return request<Run>(`/projects/${projectId}/runs`, {
    method: "POST",
    headers,
  });
}

export function rerun(runId: string): Promise<Run> {
  return request<Run>(`/runs/${runId}/rerun`, { method: "POST" });
}

export function retryAgent(runId: string, agent: string): Promise<Run> {
  return request<Run>(`/runs/${runId}/agents/${agent}/retry`, { method: "POST" });
}

export function cancelRun(runId: string): Promise<Run> {
  return request<Run>(`/runs/${runId}/cancel`, { method: "POST" });
}

export function getRun(runId: string): Promise<RunDetail> {
  return request<RunDetail>(`/runs/${runId}`);
}

export function getRunManifest(runId: string): Promise<RunManifest> {
  return request<RunManifest>(`/runs/${runId}/manifest`);
}

export function createApiKey(name: string): Promise<ApiKeyCreated> {
  return request<ApiKeyCreated>("/api-keys", {
    method: "POST",
    body: JSON.stringify({ name }),
  });
}

export function listApiKeys(): Promise<ApiKey[]> {
  return request<ApiKey[]>("/api-keys");
}

export function revokeApiKey(keyId: string): Promise<void> {
  return request<void>(`/api-keys/${keyId}`, { method: "DELETE" });
}

export function runEventsUrl(runId: string): string {
  return `${API_URL}/runs/${runId}/events`;
}

export function runWsUrl(runId: string): string {
  const base = API_URL.replace(/^http/, "ws");
  return `${base}/runs/${runId}/ws`;
}

export function resolveMediaUrl(path: string | null | undefined): string | null {
  if (!path) return null;
  if (/^https?:\/\//.test(path)) return path;
  const base = path.startsWith("/") ? path : `/${path}`;
  // Protected /media: attach the short-lived signed token when we have one
  // (browser sessions also work via cookie; the token covers <img> tags).
  if (mediaToken) {
    const sep = base.includes("?") ? "&" : "?";
    return `${API_URL}${base}${sep}t=${encodeURIComponent(mediaToken)}`;
  }
  return `${API_URL}${base}`;
}

// ---------------------------------------------------------------------------
// Auth (OAuth/OIDC browser sessions)
// ---------------------------------------------------------------------------

export type AuthMode = "dev" | "oauth";

/** Ask the backend how to authenticate (public endpoint, no credentials). */
export async function fetchAuthMode(): Promise<{ mode: AuthMode; oauth_enabled: boolean }> {
  try {
    const res = await fetch(`${API_URL}/auth/mode`, { cache: "no-store" });
    if (!res.ok) return { mode: "oauth", oauth_enabled: false };
    return (await res.json()) as { mode: AuthMode; oauth_enabled: boolean };
  } catch {
    return { mode: "oauth", oauth_enabled: false };
  }
}

export function signInUrl(nextPath?: string): string {
  const next = nextPath ? encodeURIComponent(nextPath) : "";
  return `${API_URL}/auth/login${next ? `?next_url=${next}` : ""}`;
}

export async function fetchMe(): Promise<User | null> {
  try {
    const res = await fetch(`${API_URL}/auth/me`, {
      credentials: "include",
      cache: "no-store",
      headers: apiKeyHeader(),
    });
    if (res.status === 401 || res.status === 403) return null;
    if (!res.ok) return null;
    return (await res.json()) as User;
  } catch {
    return null;
  }
}

function apiKeyHeader(): Record<string, string> {
  const key = getApiKey();
  return key ? { "X-API-Key": key } : {};
}

export async function signOut(): Promise<void> {
  await fetch(`${API_URL}/auth/logout`, {
    method: "POST",
    credentials: "include",
    headers: apiKeyHeader(),
  }).catch(() => {});
}

/** Fetch a fresh signed media token (requires an authenticated session). */
export async function refreshMediaToken(): Promise<string | null> {
  try {
    const res = await fetch(`${API_URL}/auth/media-token`, {
      credentials: "include",
      cache: "no-store",
      headers: apiKeyHeader(),
    });
    if (!res.ok) return null;
    const body = (await res.json()) as { token: string };
    mediaToken = body.token;
    return body.token;
  } catch {
    return null;
  }
}

export function getProjectStats(projectId: string): Promise<ProjectStats> {
  return request<ProjectStats>(`/projects/${projectId}/stats`);
}

export function getReadiness(): Promise<Readiness> {
  return request<Readiness>("/config/readiness");
}

// Regenerate a completed/failed run from a chosen stage (drops that stage and
// everything after, then resumes). Shares the retry endpoint.
export function regenerateFromAgent(runId: string, agent: string): Promise<Run> {
  return retryAgent(runId, agent);
}
