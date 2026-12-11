import type {
  AgentBranches,
  AgentRepos,
  AgentState,
  AgentTask,
  Attachment,
  Checkpoint,
  ConversationDetail,
  ConversationSummary,
  Costs,
  Delivery,
  Knowledge,
  KnowledgeRecord,
  LlmState,
  Me,
  ImageStatus,
  ModelsCatalogRow,
  PreviewInfo,
  Projects,
  ReleaseState,
  RoutingDecision,
  RoutingState,
  Status,
  Timeline,
  TicketDetail,
  TicketList,
  BillingOverview,
  AgentToolsState,
  TaskEvidence,
  XboxBuild,
  XboxLive,
  XboxJob,
  XboxStatus,
  EngineRegistry,
  UnityLicenceStatus,
  XboxTaskState,
} from "./types";

export const API_BASE = (import.meta.env.VITE_API_BASE as string | undefined) || "/autopilot/api/";

export class ApiError extends Error {
  status: number;
  code: string;

  constructor(message: string, status = 0, code = "error") {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

type Json = Record<string, unknown>;

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method || "GET").toUpperCase();
  const headers = new Headers(init.headers);
  if (init.body && !(init.body instanceof FormData) && !(init.body instanceof Blob)) {
    headers.set("Content-Type", "application/json");
  }
  if (method !== "GET" && method !== "HEAD") headers.set("X-Vellur-Request", "1");
  if (import.meta.env.VITE_SYNAPSE === "1" && method === "POST" && (path === "tickets" || path === "agent/tasks")) {
    headers.set("Idempotency-Key", crypto.randomUUID());
  }
  const response = await fetch(API_BASE + path.replace(/^\/+/, ""), {
    ...init,
    headers,
    credentials: "same-origin",
    cache: method === "GET" ? "no-store" : init.cache,
  });
  const text = await response.text();
  let body: Json = {};
  if (text) {
    try {
      body = JSON.parse(text) as Json;
    } catch {
      body = {};
    }
  }
  if (!response.ok) {
    const detail = typeof body.detail === "string" ? body.detail : "";
    const message = String(body.message || detail || `HTTP ${response.status}`);
    throw new ApiError(message, response.status, String(body.error || detail || "error"));
  }
  return body as T;
}

/** The same request helper for screens that keep their own API module (Game Studio: views/gamestudio/api.ts). */
export const apiRequest = request;

export const api = {
  me: () => request<Me>("auth/me"),
  login: (password: string) =>
    request<{ ok: boolean; must_change?: boolean }>("auth/login", {
      method: "POST",
      body: JSON.stringify({ password }),
    }),
  logout: () => request<{ ok: boolean }>("auth/logout", { method: "POST" }),
  changePassword: (current: string, next: string) =>
    request<{ ok: boolean }>("auth/change", { method: "POST", body: JSON.stringify({ current, new: next }) }),

  status: () => request<Status>("status"),
  publicStatus: () => request<Status>("public/status"),

  conversations: () => request<{ conversations: ConversationSummary[] }>("conversations"),
  conversation: (id: number) => request<ConversationDetail>(`conversations/${id}`),
  renameConversation: (id: number, title: string) =>
    request<ConversationSummary>(`conversations/${id}`, { method: "PATCH", body: JSON.stringify({ title }) }),
  setConversationScope: (id: number, learning_project: string) =>
    request<ConversationSummary>(`conversations/${id}`, { method: "PATCH", body: JSON.stringify({ learning_project }) }),
  deleteConversation: (id: number) =>
    request<{ ok: boolean }>(`conversations/${id}`, { method: "DELETE" }),
  newConversation: (body: { title?: string; model?: string } = {}) =>
    request<{ id: number } & ConversationSummary>("conversations", { method: "POST", body: JSON.stringify(body) }),

  costs: () => request<Costs>("costs"),
  timeline: (query = "") => request<Timeline>(`timeline${query ? `?${query}` : ""}`),
  llm: () => request<LlmState>("llm"),
  updateRoutes: (routes: Record<string, string[]>) =>
    request<LlmState>("llm/routes", { method: "PUT", body: JSON.stringify(routes) }),
  hyperaiConnect: (host: string, port: number) =>
    request<Json>("hyperai/connect", { method: "POST", body: JSON.stringify({ host, port }) }),
  providerCheck: (name: string) =>
    request<Json>(`providers/${encodeURIComponent(name)}/check`, { method: "POST", body: "{}" }),
  testModel: (target: string) =>
    request<Json>("llm/test", { method: "POST", body: JSON.stringify({ target }) }),
  models: () =>
    request<{ models: ModelsCatalogRow[]; capabilities: Record<string, string[]> }>("llm/models"),
  saveProvider: (name: string, changes: Json) =>
    request<LlmState>(`llm/providers/${encodeURIComponent(name)}`, {
      method: "PUT",
      body: JSON.stringify(changes),
    }),
  deleteProvider: (name: string) =>
    request<Json>(`llm/providers/${encodeURIComponent(name)}`, { method: "DELETE" }),
  /** Fetch the provider's published model list now (stored on the server); returns the models found. */
  loadCatalog: (name: string) =>
    request<{ models: Array<Json> }>(`llm/providers/${encodeURIComponent(name)}/catalog`, { method: "POST", body: "{}" }),
  catalog: (name: string) =>
    request<{ models: Array<Json>; ts: number | null }>(`llm/providers/${encodeURIComponent(name)}/catalog`),
  routing: () => request<RoutingState>("routing"),
  saveRouting: (changes: Json) =>
    request<RoutingState>("routing", { method: "PUT", body: JSON.stringify(changes) }),
  routingDecision: (id: string) => request<RoutingDecision>(`routing/decisions/${encodeURIComponent(id)}`),
  imageStatus: () => request<ImageStatus>("images/status"),
  listImages: (query = "") =>
    request<{ images: Array<{ id: string; url: string; [key: string]: unknown }> }>(`images${query ? `?${query}` : ""}`),

  agent: () => request<AgentState>("agent"),
  repos: () => request<AgentRepos>("agent/repos"),
  branches: (repo: string) => request<AgentBranches>(`agent/branches?repo=${encodeURIComponent(repo)}`),
  task: (id: number) => request<AgentTask>(`agent/tasks/${id}`),
  setVerificationProfile: (id: number, profile: "auto" | "game") =>
    request<{ verification_profile: "auto" | "game" }>(`agent/tasks/${id}/verification-profile`, {
      method: "PATCH",
      body: JSON.stringify({ profile }),
    }),
  criticModels: () => request<{ models: Array<{ target: string; price: [number, number] }> }>("agent/visual-critic/models"),
  createTask: (body: Json) => request<AgentTask>("agent/tasks", { method: "POST", body: JSON.stringify(body) }),
  sendTaskMessage: (id: number, text: string, attachments: string[] = []) =>
    request<Json>(`agent/tasks/${id}/messages`, {
      method: "POST",
      body: JSON.stringify({ text, attachments }),
    }),
  taskDiff: (id: number) => request<{ diff?: string; [key: string]: unknown }>(`agent/tasks/${id}/diff`),
  publishTask: (id: number) => request<AgentTask>(`agent/tasks/${id}/publish`, { method: "POST", body: "{}" }),
  pushTask: (id: number) => request<AgentTask>(`agent/tasks/${id}/publish-direct`, { method: "POST", body: "{}" }),
  delivery: (id: number) => request<Delivery>(`agent/tasks/${id}/delivery`),
  cancelTask: (id: number) => request<AgentTask>(`agent/tasks/${id}/cancel`, { method: "POST", body: "{}" }),
  taskPreview: (id: number) => request<PreviewInfo>(`agent/tasks/${id}/preview`, { method: "POST", body: "{}" }),
  checkpoints: (id: number) => request<{ checkpoints: Checkpoint[] }>(`agent/tasks/${id}/checkpoints`),
  saveCheckpoint: (id: number, label: string) =>
    request<Json>(`agent/tasks/${id}/checkpoints`, { method: "POST", body: JSON.stringify({ label }) }),
  restoreCheckpoint: (id: number, checkpointId: string) =>
    request<Json>(`agent/tasks/${id}/restore`, {
      method: "POST",
      body: JSON.stringify({ id: checkpointId }),
    }),
  release: () => request<ReleaseState>("release"),

  tickets: () => request<TicketList>("tickets"),
  ticket: (id: number) => request<TicketDetail>(`tickets/${id}`),
  createTicket: (body: Json) => request<TicketDetail>("tickets", { method: "POST", body: JSON.stringify(body) }),
  updateTicket: (id: number, body: Json) => request<TicketDetail>(`tickets/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  reviseTicket: (id: number, body: { text: string; attachments?: string[]; model?: string; override_budget?: boolean; question?: boolean }) =>
    request<TicketDetail>(`tickets/${id}/revise`, { method: "POST", body: JSON.stringify(body) }),
  ticketAction: (id: number, action: "accept" | "close" | "reopen" | "cancel" | "retry", text = "") =>
    request<TicketDetail>(`tickets/${id}/${action}`, { method: "POST", body: JSON.stringify({ text }) }),
  commentTicket: (id: number, text: string) =>
    request<TicketDetail>(`tickets/${id}/comments`, { method: "POST", body: JSON.stringify({ text }) }),
  createRepo: (name: string, isPrivate: boolean) =>
    request<{ repo: { name: string; default_branch: string; private: boolean; url: string } }>("agent/repos", {
      method: "POST",
      body: JSON.stringify({ name, private: isPrivate }),
    }),
  agentTools: () => request<AgentToolsState>("agent/tools"),
  toolDoctor: (tool: string) => request<Json>(`agent/tools/${tool}/doctor`, { method: "POST", body: "{}" }),
  taskEvidence: (id: number) => request<TaskEvidence>(`agent/tasks/${id}/evidence`),
  xbox: () => request<XboxStatus>("xbox"),
  xboxEngines: () => request<EngineRegistry>("xbox/engines"),
  xboxUnity: () => request<UnityLicenceStatus>("xbox/unity"),
  xboxUnitySave: (body: { licence: string; email: string; password: string }) =>
    request<UnityLicenceStatus>("xbox/unity", { method: "POST", body: JSON.stringify(body) }),
  xboxUnityForget: () => request<UnityLicenceStatus>("xbox/unity", { method: "DELETE" }),
  xboxConsole: (body: { host: string; port: number; name?: string; pin_sha256?: string }) =>
    request<XboxStatus["console"]>("xbox/console", { method: "POST", body: JSON.stringify(body) }),
  xboxCertificate: () => request<NonNullable<XboxStatus["certificate"]>>("xbox/certificate", { method: "POST", body: "{}" }),
  xboxPairing: () => request<{ code: string; expires: number }>("xbox/pairing", { method: "POST", body: "{}" }),
  xboxRevoke: (id: number) => request<{ ok: boolean }>(`xbox/relays/${id}`, { method: "DELETE" }),
  xboxDiagnose: () => request<XboxJob>("xbox/diagnose", { method: "POST", body: "{}" }),
  xboxProbe: () => request<XboxJob>("xbox/probe", { method: "POST", body: "{}" }),
  xboxTrustCertificate: (fingerprint: string) =>
    request<XboxJob>("xbox/console/trust-certificate", { method: "POST", body: JSON.stringify({ fingerprint }) }),
  xboxTask: (tid: number) => request<XboxTaskState>(`xbox/tasks/${tid}`),
  xboxBuild: (tid: number, deploy = false) =>
    request<XboxBuild>(`xbox/tasks/${tid}/build${deploy ? "?deploy=true" : ""}`, { method: "POST", body: "{}" }),
  xboxAction: (bid: number, action: string) =>
    request<XboxJob>(`xbox/builds/${bid}/actions`, { method: "POST", body: JSON.stringify({ action }) }),
  xboxConfirm: (bid: number, stage: string, ok: boolean, note = "") =>
    request<XboxBuild>(`xbox/builds/${bid}/confirm`, { method: "POST", body: JSON.stringify({ stage, ok, note }) }),
  xboxLive: (bid: number) => request<XboxLive>(`xbox/builds/${bid}/live`),
  xboxLiveLink: (bid: number) => request<{ url: string; expires_in: number }>(`xbox/builds/${bid}/live-link`, { method: "POST", body: "{}" }),
  xboxPackageUrl: (bid: number) => `${API_BASE}xbox/builds/${bid}/package`,
  xboxShotUrl: (jid: number) => `${API_BASE}xbox/jobs/${jid}/screenshot`,
  billing: (refresh = false) => request<BillingOverview>(`billing${refresh ? "?refresh=true" : ""}`),

  projects: () => request<Projects>("projects"),
  knowledge: (project: string, query = "") =>
    request<Knowledge>(`knowledge?project=${encodeURIComponent(project)}${query ? `&q=${encodeURIComponent(query)}` : ""}`),
  createKnowledge: (body: Json) =>
    request<KnowledgeRecord>("knowledge", { method: "POST", body: JSON.stringify(body) }),
  updateKnowledge: (id: number, body: Json) =>
    request<KnowledgeRecord>(`knowledge/${id}`, { method: "PUT", body: JSON.stringify(body) }),
  deleteKnowledge: (id: number) =>
    request<{ ok: boolean }>(`knowledge/${id}`, { method: "DELETE" }),
  lockKnowledge: (id: number, locked: boolean) =>
    request<KnowledgeRecord>(`knowledge/${id}/lock`, { method: "POST", body: JSON.stringify({ locked }) }),
  startGpu: (provider?: string) =>
    request<{ session: unknown }>("start", { method: "POST", body: JSON.stringify({ provider }) }),
  stopGpu: () => request<{ session: unknown }>("stop", { method: "POST", body: "{}" }),
  protectGpu: (minutes: number) =>
    request<{ protected_until: number }>("protect", { method: "POST", body: JSON.stringify({ minutes }) }),
  taskEvents: (id: number, after = 0) =>
    request<{ events: Array<Record<string, unknown>>; task: AgentTask; has_more: boolean }>(
      `agent/tasks/${id}/events?after=${after}`,
    ),
  /** The newest `tail` events (before event id `before` when given) and whether older ones exist. */
  taskEventsTail: (id: number, tail: number, before = 0) =>
    request<{ events: Array<Record<string, unknown>>; task: AgentTask; earlier: boolean }>(
      `agent/tasks/${id}/events?tail=${tail}${before ? `&before=${before}` : ""}`,
    ),

  settings: () => request<Json>("settings"),
  updateSettings: (changes: Json) =>
    request<Json>("settings", { method: "PUT", body: JSON.stringify(changes) }),
  setGithubToken: (token: string) =>
    request<{ github_token_set: boolean; github: Json }>("agent/github", {
      method: "PUT",
      body: JSON.stringify({ token }),
    }),
  checkGithub: (repo: string, branch: string) =>
    request<Json>(`agent/github/check?repo=${encodeURIComponent(repo)}&branch=${encodeURIComponent(branch)}`),
  approveRelease: (sha: string) =>
    request<Json>("release/approve", { method: "POST", body: JSON.stringify({ sha }) }),
  setReleaseAuto: (on: boolean) =>
    request<Json>("release/auto", { method: "POST", body: JSON.stringify({ on }) }),
  cancelRelease: () => request<Json>("release/cancel", { method: "POST", body: "{}" }),
  rollbackRelease: () => request<Json>("release/rollback", { method: "POST", body: "{}" }),
};

export async function uploadAttachment(file: File): Promise<Attachment> {
  const response = await fetch(API_BASE + "attachments", {
    method: "POST",
    credentials: "same-origin",
    headers: {
      "X-Vellur-Request": "1",
      "X-Filename": file.name,
      "Content-Type": file.type || "application/octet-stream",
    },
    body: file,
  });
  const body = (await response.json().catch(() => ({}))) as Json;
  if (!response.ok) throw new ApiError(String(body.message || `HTTP ${response.status}`), response.status);
  return body as unknown as Attachment;
}

export interface StreamHandlers {
  onDelta: (text: string) => void;
  onDone?: (done: Json) => void;
  onError?: (message: string) => void;
  onStatus?: (text: string) => void;
}

// The controller streams OpenAI-compatible chunks as Server-Sent Events over a POST fetch.
export async function streamChat(
  conversationId: number,
  body: { content: string; model?: string; attachments?: string[] },
  handlers: StreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch(API_BASE + `conversations/${conversationId}/messages`, {
    method: "POST",
    credentials: "same-origin",
    signal,
    headers: {
      "Content-Type": "application/json",
      "X-Vellur-Request": "1",
      Accept: "text/event-stream",
    },
    body: JSON.stringify(body),
  });
  if (!response.ok || !response.body) {
    const text = await response.text().catch(() => "");
    let message = `HTTP ${response.status}`;
    try {
      const parsed = JSON.parse(text) as Json;
      message = String(parsed.message || parsed.detail || message);
    } catch {
      /* plain response */
    }
    throw new ApiError(message, response.status);
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let finished = false;
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";
    for (const raw of lines) {
      const line = raw.trim();
      if (!line.startsWith("data:")) continue;
      const payload = line.slice(5).trim();
      if (!payload || payload === "[DONE]") continue;
      let data: Json;
      try {
        data = JSON.parse(payload) as Json;
      } catch {
        continue;
      }
      if (data.vellur_error) {
        handlers.onError?.(String(data.vellur_error));
        finished = true;
        continue;
      }
      if (data.vellur_done) {
        handlers.onDone?.(data);
        finished = true;
        continue;
      }
      if (data.vellur_status) {
        handlers.onStatus?.(String(data.vellur_status));
        continue;
      }
      const choices = data.choices as Array<{ delta?: { content?: string }; message?: { content?: string } }> | undefined;
      const delta = choices?.[0]?.delta?.content ?? choices?.[0]?.message?.content;
      if (delta) handlers.onDelta(delta);
    }
  }
  if (!finished) handlers.onDone?.({});
}
