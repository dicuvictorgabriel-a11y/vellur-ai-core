export type UnknownRecord = Record<string, unknown>;

export interface Me {
  logged_in: boolean;
  must_change?: boolean;
  password_set?: boolean;
  preview?: boolean;
}

export interface ConversationSummary {
  id: number;
  title: string;
  model: string;
  created: number;
  updated: number;
}

export interface Attachment {
  id: string;
  name: string;
  mime?: string;
  size?: number;
  kind?: string;
}

export interface ChatMessage {
  id: number;
  conv_id: number;
  role: "user" | "assistant" | "system" | string;
  content: string;
  created: number;
  meta?: {
    attachments?: Attachment[];
    images?: Array<{ id?: string; url?: string; rel?: string; alt?: string }>;
    model?: string;
    target?: string;
    cost_usd?: number;
    [key: string]: unknown;
  };
}

export interface ConversationDetail extends ConversationSummary {
  learning_project?: string | null;
  effective_learning_project?: string;
  messages: ChatMessage[];
  task_id?: number | null;
}

export interface Budget {
  month: string;
  budget_usd: number;
  total_usd: number;
  confirmed_usd: number;
  estimated_unconfirmed_usd: number;
  remaining_usd: number;
  percent: number;
  exhausted: boolean;
  all_in_total_usd?: number;
  fixed_outside_budget_usd?: number;
  note?: string;
  [key: string]: unknown;
}

export interface SessionInfo {
  provider?: string;
  profile?: string;
  gpu?: string;
  gpu_name?: string;
  price_per_hour?: number;
  rate_usd_per_hour?: number;
  address?: string;
  ssh_host?: string;
  ssh_port?: number;
  started_at?: number;
  vram_gb?: number;
  [key: string]: unknown;
}

export interface ProviderInfo {
  provider: string;
  configured: boolean;
  detail: string;
  automated: boolean;
}

export interface Status {
  phase: string;
  live_mode: boolean;
  enabled: boolean;
  session: SessionInfo | null;
  explain: string;
  provider: { name: string; display: string; automated: boolean };
  inflight: number;
  queued: number;
  last_activity?: number;
  idle_shutdown_in_s?: number | null;
  protected_until?: number | null;
  termination?: string | null;
  budget: Budget;
  balances?: Record<string, unknown>;
  providers: ProviderInfo[];
  profiles: Record<string, { label: string; model: string; min_vram_gb: number; context: number; verified: string }>;
  settings: Record<string, unknown> & {
    idle_timeout_min?: number;
    preferred_provider?: string;
    profile?: string;
    auto_start_paid?: boolean;
    [key: string]: unknown;
  };
}

export interface CostRow {
  target: string;
  requests: number;
  ok: number;
  in_tokens: number;
  out_tokens: number;
  cost_usd: number;
  avg_ms: number;
  cost_source: string;
}

export interface CostDay {
  day: string;
  requests: number;
  cost_usd: number;
  in_tokens: number;
  out_tokens: number;
}

export interface Costs {
  month: string;
  budget: Budget;
  by_target: CostRow[];
  by_day: CostDay[];
  by_use: Array<{ name: string; usd: number; in_budget?: boolean }>;
  fixed_costs: Array<{ name?: string; usd?: number; amount_usd?: number; [key: string]: unknown }>;
  subscriptions: Array<{ name?: string; usd?: number; amount_usd?: number; [key: string]: unknown }>;
  efficiency?: UnknownRecord;
  token_efficiency?: UnknownRecord;
}

export interface LlmTarget {
  target: string;
  usable: boolean;
  code: string;
  why: string;
  price: [number, number];
  [key: string]: unknown;
}

export interface LlmState {
  roles: Record<string, string>;
  routes: Record<string, string[]>;
  effective: Record<string, LlmTarget[]>;
  providers: Array<{ name: string; display?: string; configured?: boolean; [key: string]: unknown }>;
  catalog: Array<{ target: string; name?: string; provider?: string; [key: string]: unknown }>;
  prices?: Record<string, [number, number]>;
  image_prices?: Record<string, number>;
  images?: { max_usd?: number; agent_max_usd?: number; confirm_paid?: boolean; agent?: boolean; [key: string]: unknown };
  budget_exhausted?: boolean;
  [key: string]: unknown;
}

export interface RoutingState {
  mode: string;
  active?: boolean;
  modes: string[];
  allowance_usd: number;
  task_limit_usd: number;
  spent_month_usd?: number;
  reserved_usd?: number;
  available_usd?: number;
  reserved_calls?: number;
  pool?: string[];
  decisions?: Array<{ id: number; ts: number; tag?: string; role?: string; policy?: string; chosen?: string; est_usd?: number; outcome?: string; [key: string]: unknown }>;
  [key: string]: unknown;
}

export interface RoutingDecision {
  id: string;
  chosen: string;
  reason?: string;
  required?: string;
  ranked?: Array<{ target: string; usable: boolean; why: string; [key: string]: unknown }>;
  [key: string]: unknown;
}

export interface ModelsCatalogRow {
  target: string;
  provider?: string;
  id?: string;
  maker?: string;
  model?: string;
  in?: number;
  out?: number;
  ctx?: number;
  image_price?: number;
  capabilities?: string[];
  labels?: string[];
  vision?: number;
  image_generation?: number;
  tool_call?: number;
  coding?: number;
  free?: number;
  usable?: number;
  [key: string]: unknown;
}

export interface ImageStatus {
  available?: boolean;
  target?: string;
  price_per_image?: number;
  price_source?: string;
  suggested?: Array<{ target: string; price?: number; [key: string]: unknown }>;
  [key: string]: unknown;
}

export interface TimelineEvent {
  id: number;
  event_id?: string;
  project?: string;
  task_id?: number | null;
  conv_id?: number | null;
  occurred_at: number;
  source?: string;
  event_type?: string;
  category?: string;
  title: string;
  detail?: string;
  outcome?: string;
  data?: UnknownRecord;
  [key: string]: unknown;
}

export interface Timeline {
  events: TimelineEvent[];
  categories?: string[];
  synced_at?: number;
  added?: number;
}

export interface AgentModelToken {
  target: string;
  label?: string;
  role?: string;
  ok?: boolean;
  [key: string]: unknown;
}

export interface AgentTask {
  preview_modified?: number | null;
  id: number;
  tools?: string[];
  project?: string;
  repo?: string;
  prompt?: string;
  state?: string;
  outcome?: string | null;
  why?: string;
  pr_url?: string;
  title?: string;
  error?: string | null;
  base?: string;
  files_changed?: number;
  can_publish?: boolean;
  publish_why?: string;
  can_message?: boolean;
  branch?: string;
  model?: string;
  effective_model?: string;
  created?: number;
  updated?: number;
  started?: number;
  finished?: number;
  cost_usd?: number;
  report?: AgentReport | null;
  quality?: TaskQuality | Record<string, never>;
  workflow?: TaskWorkflow | Record<string, never>;
  [key: string]: unknown;
}

/** How NOVA classified the request and which skills it gave the agent (app/workflow.py, docs/intelligence/). */
export interface TaskWorkflow {
  class: string;
  title: string;
  reason: string;
  visual: boolean;
  scope: "full" | "small" | "";
  large: boolean;
  stages: string[];
  conditional: Record<string, string>;
  skills: string[];
}

/** NOVA's own verification of a delivery (app/quality.py), separate from the agent's claim and the owner's acceptance. */
export interface TaskQuality {
  enabled: boolean;
  verification_profile?: "auto" | "game";
  delivery: "verified" | "unverified" | "failed" | "pending" | string;
  run?: number | null;
  checked_at?: number | null;
  criteria: Array<{ id: string; text: string; level: string; source: string; status: string; why: string }>;
  checks: Array<{ id: string; label: string; status: string; detail: string; mandatory: boolean }>;
  blockers: string[];
  attempts: number;
  limit: number;
  history: Array<{ run: number; delivery: string; failed: string[]; attempt: number; at: number }>;
  budget_usd: number;
  cost_usd: number;
  seconds?: number | null;
  shots?: string[];
}

export interface AgentReport {
  run?: number;
  outcome?: string;
  why?: string;
  sections?: Record<string, string>;
  tests?: Array<{ command: string; exit: number; status?: string; test?: boolean }>;
  files?: Array<{ path: string; status: string; added: number; removed: number }>;
  shots?: Array<{ name: string; [key: string]: unknown }>;
  errors?: string[];
  [key: string]: unknown;
}

export interface AgentState {
  available: boolean;
  why: string;
  tasks: AgentTask[];
  models?: AgentModelToken[];
  github_token_set?: boolean;
  [key: string]: unknown;
}

export interface AgentEvent {
  id: number;
  task_id?: number;
  ts?: number;
  kind?: string;
  type?: string;
  data?: UnknownRecord;
  [key: string]: unknown;
}

export interface AgentRepo {
  name: string;
  default_branch?: string;
  private?: boolean;
  pushed_at?: string;
}

export interface AgentRepos {
  github_token_set: boolean;
  repos: AgentRepo[];
}

export interface AgentBranches {
  default: string;
  branches: string[];
}

export interface ProjectInfo {
  repo: string;
  name: string;
  tasks: number;
  updated: number;
  last?: AgentTask | null;
  cost?: { confirmed_usd: number; estimated_usd: number; unpriced_requests: number };
  knowledge?: number;
}

export interface Projects {
  projects: ProjectInfo[];
  installed?: string;
  self_repo?: string;
}

export interface KnowledgeRecord {
  id: number;
  namespace?: string;
  key?: string;
  title?: string;
  body?: string;
  status?: string;
  tags?: string;
  paths?: string;
  project?: string;
  source?: string;
  version?: number;
  locked?: boolean | number;
  updated?: number;
  [key: string]: unknown;
}

export interface Knowledge {
  records: KnowledgeRecord[];
  namespaces?: string[];
  project?: string;
  [key: string]: unknown;
}

export interface ReleaseState {
  approved: string;
  approved_at: number;
  request: string;
  installed: string;
  previous: string;
  last: string;
  seen: number;
  auto?: boolean;
  auto_at?: number;
  repo: string;
  branch: string;
  installer_active: boolean;
  latest: { sha?: string; message?: string; date?: string; [key: string]: unknown } | null;
  error: string;
}

export interface Delivery {
  task?: AgentTask;
  repo?: string;
  base?: string;
  branch?: string;
  pr?: {
    number?: number;
    title?: string;
    url?: string;
    state?: string;
    draft?: boolean;
    merged?: boolean;
  } | null;
  merge_sha?: string;
  installed?: string;
  tracks_deploy?: boolean;
  checked_at?: number;
  errors?: string[];
  stages?: Array<{ key: string; label: string; status: string; detail?: string }>;
  [key: string]: unknown;
}

export interface PreviewInfo {
  modified?: number | null;
  mode?: string;
  why?: string;
  url?: string;
  [key: string]: unknown;
}

export interface Checkpoint {
  id: string;
  label: string;
  created?: number;
  [key: string]: unknown;
}

export interface TicketExecution {
  id: number;
  state?: string;
  outcome?: string | null;
  files_changed?: number;
  pr_url?: string;
  error?: string | null;
  runs?: number;
  model?: string;
  started?: number;
  ended?: number;
}

export interface Ticket {
  id: number;
  number: string;
  title: string;
  description: string;
  type: string;
  type_label: string;
  profile: string;
  profile_label: string;
  project: string;
  repo: string;
  base: string;
  model: string;
  priority: string;
  acceptance: string;
  budget_usd: number;
  budget_left_usd: number | null;
  status: string;
  revision: number;
  resolution: string;
  legacy: number;
  created: number;
  updated: number;
  resolved_at?: number | null;
  closed_at?: number | null;
  cost_usd: number;
  executions: number;
  task_id: number | null;
  execution: TicketExecution | null;
  owner_action: string;
  warning?: string;
  options?: { analysis?: { target?: string; authorized?: boolean; web?: boolean; scope?: string; expected?: string } };
}

export interface TicketEvent {
  id: number;
  ts: number;
  kind: string;
  actor: string;
  data: Record<string, unknown>;
}

export interface TicketDetail extends Ticket {
  runs: Array<{ task_id: number; revision: number; mode: string; created: number; state?: string; outcome?: string; cost_usd: number; model?: string }>;
  events: TicketEvent[];
  allowed: string[];
}

export interface TicketList {
  tickets: Ticket[];
  types: Record<string, string>;
  profiles: Record<string, { label: string; model: string }>;
  type_profile: Record<string, string>;
  statuses: string[];
}

export interface ProviderBilling {
  name: string;
  display: string;
  enabled: boolean;
  key_set: boolean;
  plan: string;
  billing_url: string;
  supports_balance: boolean;
  balance?: { total_credits: number | null; total_usage: number | null; available: number | null } | null;
  key?: { label?: string; limit?: number | null; usage?: number | null; limit_remaining?: number | null; is_free_tier?: boolean; usage_daily?: number | null; usage_weekly?: number | null; usage_monthly?: number | null } | null;
  errors?: string[];
  low?: boolean;
  note?: string;
  checked_at?: number;
}

export interface BillingOverview {
  providers: ProviderBilling[];
  low_credit_usd: number;
  topup: string;
}

export interface ToolCapability { id: string; label: string; status: string; missing: string; dynamic: boolean }
export interface AgentToolInfo {
  id: string;
  name: string;
  installed: boolean;
  version: string;
  transport?: string;
  capabilities: ToolCapability[];
  doctor?: {
    healthy: boolean; version?: string; tools?: number; error?: string; checked_at?: number; checks?: Array<{ name: string; ok: boolean }>;
    webgl2?: { supported: boolean; version?: string; renderer?: string } | null; rendered?: boolean; screenshots?: string[];
    clicked?: number; playwright_cli?: string; axe?: boolean;
  } | null;
  offered_static?: string[];
  offered_web_extra?: string[];
  never_offered?: string[];
  resources?: string;
  catalog_size?: number;
}
export interface AgentToolsState {
  settings: { agent_tools_rea: boolean; agent_tools_rea_web: boolean; agent_quality_gate?: boolean; agent_quality_corrections?: number; agent_workflow_intelligence?: boolean; agent_design_intelligence?: boolean };
  tools: AgentToolInfo[];
  error: string;
  runner?: "ok" | "outdated" | "unreachable" | "error";
}
export interface EvidenceFinding { id: string; kind: string; title: string; detail: string; evidence: Array<{ tool: string; ref: string; excerpt: string }> }
export interface TaskEvidence {
  evidence: {
    question: string;
    summary: string;
    target: { kind: string; ref: string };
    findings: EvidenceFinding[];
    limitations: string[];
    recommendations: string[];
    unknowns: string[];
    tests: Array<{ command: string; status: string }>;
  } | null;
  problems: string[];
  documents: Array<{ name: string; text: string }>;
  files: Array<{ name: string; size: number }>;
  calls: Array<{ run?: number; tool: string; status: string; input: string; output_chars: number; error: string; ms: number | null }>;
  source?: string;
  saved_at?: number;
  tools?: { tools: string[]; analysis?: { target?: string; web?: boolean; scope?: string } };
}

/* ── Xbox (docs/XBOX.md) ─────────────────────────────────────────────────────────────────────────── */
export type XboxStageKey =
  | "implementation" | "native_build" | "package_validated" | "ready" | "deployed" | "launched"
  | "hardware_verified" | "owner_accepted";

export interface XboxStage {
  key: XboxStageKey;
  label: string;
  status: "done" | "failed" | "pending" | "unknown";
  at?: number;
  detail?: string;
  by?: string;
}

export interface XboxJob {
  id: number;
  build_id: number | null;
  action: string;
  status: "queued" | "claimed" | "done" | "failed" | "expired";
  created: number;
  finished: number | null;
  ok: boolean | null;
  detail: string;
  log: string;
  screenshot: boolean;
  /** Read-only capability probe (relay 1.2.0+): what the console's Device Portal answered, measured on it. */
  probe?: XboxProbe | null;
}

export interface XboxProbe {
  endpoints: { path: string; ok: boolean; status: number | null; ms: number; bytes: number; facts: Record<string, unknown> | null; error: string }[];
  screenshots: { ms?: number; bytes?: number; error?: string }[];
  screenshot_fps: number;
}

export interface XboxBuild {
  id: number;
  task_id: number;
  run: number;
  created: number;
  identity: string;
  name: string;
  version: string;
  sha256: string;
  size: number;
  stages: XboxStage[];
  downloadable: boolean;
  file: string;
  facts: { tests?: { ok?: boolean; passed?: number; total?: number }; build?: Record<string, unknown>; project?: string };
  jobs: XboxJob[];
  web?: XboxWeb;
}

/** Live Game Studio: the browser build of the same Godot project (never evidence about the console). */
export interface XboxWeb {
  available: boolean;
  ok?: boolean;
  error?: string;
  engine_version?: string;
  version?: string;
  source?: { commit?: string; dirty?: boolean | null };
  bytes?: number;
  seconds?: number;
  note?: string;
  /** nova-webcheck: sustained runtime check of this browser build (docs/RUNTIME-INTEGRITY.md). */
  runtime?: XboxWebRuntime;
}

export interface XboxWebRuntime {
  ran?: boolean;
  ok?: boolean;
  verdict?: string;
  detail?: string;
  seconds?: number;
  errors?: { total?: number; unique?: number; rate_per_s?: number; by_source?: Record<string, number> };
  problems?: string[];
  warnings?: string[];
  phases?: { name: string; seconds: number; errors: number; error_rate_per_s: number }[];
}

export interface XboxLiveVersion {
  id: number;
  task_id: number;
  version: string;
  created: number;
  commit: string;
  ready: boolean;
}

export interface XboxLive {
  build: XboxBuild;
  versions: XboxLiveVersion[];
  latest: number | null;
  ticket_id: number | null;
  note: string;
}

export interface XboxRelay {
  id: number;
  name: string;
  created: number;
  last_seen: number | null;
  online: boolean;
  info: { version?: string; platform?: string; openappx?: string; cert_installed?: boolean; console?: XboxDiagnostics };
}

export interface XboxDiagnostics {
  reachable?: boolean;
  auth?: string | null;
  pin_ok?: boolean | null;
  identity_ok?: boolean | null;
  dev_mode?: boolean | null;
  os_version?: string;
  machine_name?: string;
  address?: string;
  detail?: string;
  checked_at?: number;
}

export type EngineLevel = "unavailable" | "engine_feature" | "implemented" | "build_verified" | "hardware_verified";

export interface EngineRegistry {
  levels: Record<EngineLevel, string>;
  engines: {
    id: string; name: string; version: string; licence: string; role: string; use_when: string; template: string;
    package: { application_id: string; framework_dependency: string; graphics: string };
    risks: string[];
    capabilities: Record<string, { status: EngineLevel; how: string }>;
    summary: Partial<Record<EngineLevel, number>>;
    hardware_verified: boolean;
    evidence: { builds: number; packaged: number; launched: number; hardware_verified: number;
      last_hardware_build: { id: number; version: string } | null;
      toolchain: { compiler: string; engine: string; dependencies: string[] } | null };
  }[];
  evaluated: { id: string; name: string; licence: string; verdict: string; reason: string }[];
}

/** The owner's Unity licence for the Unity route (docs/UNITY.md): write-only, the server never returns it. */
export interface UnityLicenceStatus {
  saved: boolean;
  email: string;
  updated?: number;
  ci: boolean;
  minutes: number;
  secrets: Record<string, number>;
}

export interface XboxStatus {
  state: "no_relay" | "relay_offline" | "unreachable" | "awaiting_auth" | "certificate_changed" | "wrong_device" | "online";
  why: string;
  console: { host: string; port: number; name: string; pin_sha256: string };
  diagnostics: XboxDiagnostics;
  relays: XboxRelay[];
  certificate: { subject: string; thumbprint: string; sha256: string; not_after: number | null; expired: boolean | null } | null;
  publisher: string;
  queue: number;
  /** Set when the console's Device Portal certificate changed: the owner can approve the new one from here. */
  certificate_trust?: { fingerprint: string; possible: boolean; reason: string } | null;
  builds?: XboxBuild[];
  probe?: XboxJob | null;
}

export interface XboxTaskState {
  enabled: boolean;
  builds: XboxBuild[];
  status: XboxStatus;
}
