import { apiRequest as request } from "../../api/client";

/** NOVA Game Studio API (autopilot/app/gamestudio.py, docs/GAME-STUDIO.md). */

export type Vec3 = [number, number, number];
export interface Transform { p?: Vec3; r?: Vec3; s?: Vec3 }
export type Value = number | boolean | string | number[];

export interface StudioState {
  schema: number;
  revision: number;
  objects: Record<string, { t?: Transform; active?: boolean; props?: Record<string, Value> }>;
  spawned: { id: string; asset?: string; source?: string; parent?: string; name?: string }[];
  deleted: string[];
}

export interface Category { key: string; label: string; paths?: string[] }

export interface StudioBuild {
  id: number;
  target: "web" | "xbox";
  status: "running" | "done" | "failed" | "cancelled";
  commit: string;
  facts: { ci?: { url?: string; conclusion?: string; minutes?: number; errors?: string[]; reason?: string }; reason?: string; error?: string };
  xbox_build_id: number | null;
  created: number;
  updated: number;
}

export interface StudioProject {
  id: number;
  name: string;
  repo: string;
  branch: string;
  engine: string;
  origin: { kind?: string; status?: string; upstream?: string; sha?: string; editor?: string; adopted?: boolean;
    licence?: { name?: string; note?: string }; import_run?: { status?: string; conclusion?: string; url?: string } };
  state: StudioState;
  base_revision: number;
  dirty: boolean;
  protection: { categories: string[]; paths: string[] };
  settings: { quality?: "low" | "balanced" | "high"; stream?: { host: string; app: string; enabled: boolean } };
  build_id: number | null;
  can_undo: boolean;
  can_redo: boolean;
  latest_build: StudioBuild | null;
  categories: Category[];
  next?: string;
}

export interface StudioOp {
  kind: "transform" | "prop" | "active" | "spawn" | "delete" | "restore" | "replace";
  id?: string;
  key?: string;
  value?: unknown;
  previous?: unknown;
  category?: string;
  asset?: string;
  source?: string;
  label?: string;
}

export type LiveCommand = [string, ...unknown[]] | null;

export interface OpResult { op: StudioOp; live?: LiveCommand; project: StudioProject }

export interface LibraryItem {
  id: string;
  title: string;
  author: string;
  licence: string;
  category: string;
  group?: string;
  kind: string;
  page: string;
  thumbnail?: string;
  source_id: string;
  notes?: string;
  bytes?: number;
  style?: string;
}

export interface Library {
  name: string; description: string; reference: string; style_rule?: string; items: LibraryItem[];
  sources: { name: string; url: string; licence: string; note?: string }[];
  not_importable?: { name: string; url: string; licence: string; why: string }[];
}

export interface Defs {
  sha: string | null;
  defs: { schema: number; members: { type: string; member: string; category: string; label?: string; min?: number; max?: number; step?: number }[];
    assets: { key: string; label: string; resource?: string; source?: string; category?: string; licence?: string; thumbnail?: string; library_id?: string }[] };
}

const P = "studio/projects";
const json = (body: unknown, method = "POST"): RequestInit => ({ method, body: JSON.stringify(body) });

export const studioApi = {
  projects: () => request<{ projects: Pick<StudioProject, "id" | "name" | "repo" | "branch" | "build_id" | "origin">[]; categories: Category[] }>(P),
  link: (name: string, repo: string, branch: string) => request<StudioProject>(P, json({ mode: "link", name, repo, branch })),
  importPublic: (b: { name: string; url: string; ref: string; repo_name: string; game: string }) =>
    request<StudioProject>(P, json({ mode: "import", ...b })),
  project: (id: number) => request<StudioProject>(`${P}/${id}`),
  archive: (id: number) => request<{ ok: boolean }>(`${P}/${id}`, { method: "DELETE" }),
  op: (id: number, op: StudioOp) => request<OpResult>(`${P}/${id}/ops`, json({ op })),
  undo: (id: number) => request<OpResult>(`${P}/${id}/undo`, { method: "POST" }),
  redo: (id: number) => request<OpResult>(`${P}/${id}/redo`, { method: "POST" }),
  history: (id: number) => request<{ ops: { id: number; op: StudioOp; undone: boolean; created: number }[];
    checkpoints: { id: number; revision: number; message: string; commit: string; created: number }[] }>(`${P}/${id}/history`),
  save: (id: number, message = "", force = false) => request<{ revision: number; commit: string; project: StudioProject }>(`${P}/${id}/save`, json({ message, force })),
  remote: (id: number) => request<{ exists: boolean; conflict: boolean; revision?: number; compatible?: boolean; why?: string }>(`${P}/${id}/remote`),
  pull: (id: number) => request<OpResult>(`${P}/${id}/pull`, { method: "POST" }),
  restore: (id: number, cid: number) => request<OpResult>(`${P}/${id}/checkpoints/${cid}/restore`, { method: "POST" }),
  protection: (id: number, data: { categories: string[]; paths: string[] }) => request<StudioProject>(`${P}/${id}/protection`, json({ data }, "PUT")),
  settings: (id: number, data: Record<string, unknown>) => request<StudioProject>(`${P}/${id}/settings`, json({ data }, "PUT")),
  defs: (id: number) => request<Defs>(`${P}/${id}/defs`),
  saveDefs: (id: number, data: Defs["defs"]) => request<{ commit: string; needs_build: boolean }>(`${P}/${id}/defs`, json({ data }, "PUT")),
  request: (id: number, description: string) => request<{ id: number; title: string }>(`${P}/${id}/requests`, json({ description })),
  requests: (id: number) => request<{ id: number; title: string; status: string; updated: number }[]>(`${P}/${id}/requests`),
  finishImport: (id: number) => request<StudioProject>(`${P}/${id}/import/finish`, { method: "POST" }),
  builds: (id: number) => request<StudioBuild[]>(`${P}/${id}/builds`),
  build: (id: number, target: "web" | "xbox") => request<StudioBuild>(`${P}/${id}/builds`, json({ target })),
  cancelBuilds: (id: number) => request<{ cancelled: number; runs: number[] }>(`${P}/${id}/builds/cancel`, { method: "POST" }),
  host: () => request<HostStatus>("studio/host"),
  authorizeHost: (on: boolean) => request<HostStatus>("studio/host", json({ on }, "PUT")),
  projectHost: (id: number) => request<ProjectHost>(`${P}/${id}/host`),
  hostAction: (id: number, name: HostActionName) => request<HostJob>(`${P}/${id}/host/${name}`, { method: "POST" }),
  hostTry: (id: number, taskId: number) => request<HostJob>(`${P}/${id}/host/try`, json({ task_id: taskId })),
  hostSend: (id: number, jid: number) => request<{ sent: number; task_id: number }>(`${P}/${id}/host/jobs/${jid}/send`, { method: "POST" }),
  director: (id: number) => request<DirectorView>(`${P}/${id}/director`),
  directorSettings: (id: number, data: Partial<DirectorSettings>) => request<DirectorSettings>(`${P}/${id}/director`, json(data, "PUT")),
  directorCapture: (id: number, play = true) => request<HostJob>(`${P}/${id}/director/capture`, json({ play })),
  directorRecord: (id: number) => request<HostJob>(`${P}/${id}/director/record`, { method: "POST" }),
  directorScene: (id: number) => request<HostJob>(`${P}/${id}/director/scene`, { method: "POST" }),
  directorStart: (id: number) => request<HostJob>(`${P}/${id}/director/start`, { method: "POST" }),
  directorClose: (id: number) => request<HostJob>(`${P}/${id}/director/close`, { method: "POST" }),
  directorLive: (id: number, text: string) => request<LiveEntry>(`${P}/${id}/director/live`, json({ text })),
  directorLiveUndo: (id: number, index: number) => request<{ undone: number }>(`${P}/${id}/director/live/${index}/undo`, { method: "POST" }),
  directorLiveKeep: (id: number, index: number) => request<{ kept: number }>(`${P}/${id}/director/live/${index}/keep`, { method: "POST" }),
  directorNote: (id: number, body: { text: string; task_id?: number; job_id?: number; view?: View; x?: number; y?: number }) =>
    request<{ note: DirectorNote; sent: number; waiting: boolean }>(`${P}/${id}/director/notes`, json(body)),
  library: () => request<Library>("studio/library"),
  addAsset: (id: number, item: string) => request<{ asset: string; commit: string; files: string[]; bytes?: number }>(`${P}/${id}/library`, json({ id: item })),
  liveLink: (buildId: number) => request<{ url: string }>(`xbox/builds/${buildId}/live-link`, { method: "POST", body: "{}" }),
};

/** What the game's NovaStudioBridge answers (agent/unity/kit/Assets/Nova/Studio/NovaStudioBridge.cs). */
export interface SceneNode { id: string; name: string; parent: string; depth: number; active: boolean; kinds: string[]; children: number }
export interface PropDef { key: string; label: string; category: string; type: string; min?: number; max?: number; step?: number; options?: string[]; value: Value }
export interface Inspected {
  id: string;
  name: string;
  active?: boolean;
  transform?: Transform;
  world?: Vec3;
  components?: string[];
  created?: boolean;
  props: PropDef[];
}
export interface Hello { studio: number; schema: number; editing: boolean; scene: string; selected: string; tool: string; categories: string[];
  report: { revision?: number; applied?: number; missing?: string[]; refused?: string[] } }

/** Native development host on the owner's PC (app/devhost.py, relay module nova_unity_host.py). */
export type HostActionName = "get" | "open" | "compile" | "logs" | "tests" | "play" | "stop" | "screenshot" | "back" | "checkpoint";
export interface HostStatus {
  authorized: boolean;
  state: "off" | "no_relay" | "offline" | "not_enabled" | "no_uloop" | "ready";
  reason: string;
  host: { relay: string; uloop: string; root: string; projects: Record<string, { present: boolean; library: boolean; editor: string }> } | null;
}
export interface HostMessage { severity: string; file: string; line: number | null; message: string }
export interface HostJob {
  id: number; action: string; status: string; created: number; finished: number | null; ok: boolean | null; detail: string; log: string;
  screenshot: boolean; unity?: { seconds?: number; sync_seconds?: number; cache?: string; sha?: string; head?: string; changed?: string[];
    protected?: string[]; messages?: HostMessage[] } | null;
  params?: { project_id?: number; task_id?: number; sha?: string; by?: string };
  captures?: View[]; video?: string | null;
}
export interface ProjectHost {
  status: HostStatus; repo: string; branch: string; checkout: { present?: boolean; library?: boolean; editor?: string };
  jobs: HostJob[];
  metrics: { open: { seconds: number; cache?: string }[]; compile: { seconds: number }[]; try: { seconds: number }[]; ci_runs_avoided: number };
}

/** Live Director (app/director.py): real captures from the owner's Unity Editor, timeline, notes to the agent. */
export type View = "game" | "scene";
export interface DirectorSettings { auto: boolean; agent: boolean; scene: string; views: View[]; record_seconds: number; fill: boolean }
export interface TimelineEntry {
  job: number; action: string; status: string; ok: boolean | null; label: string; detail: string; created: number; finished: number | null;
  captures: View[]; video: string | null; task_id?: number; sha?: string; errors: number;
}
export interface DirectorNote { id: number; task_id: number; job_id: number | null; view: View | null; x: number | null; y: number | null;
  text: string; status: "pending" | "read" | "sent"; created: number; delivered: number | null }
export interface DirectorTask { id: number; title: string; state: string; running: boolean }
export interface DirectorView {
  settings: DirectorSettings; host: HostStatus; checkout: { present?: boolean; editor?: string; playing?: boolean; link?: boolean }; scenes: string[];
  tasks: DirectorTask[]; timeline: TimelineEntry[]; notes: DirectorNote[]; live: LiveEntry[];
  playtests?: Playtest[];
  control: { id: number; action: string; status: string; ok: boolean | null; detail: string; created: number } | null;
}
export interface Playtest { job: number; status: string; ok: boolean | null; detail: string; task_id?: number; by: string;
  created: number; shots: string[]; metrics: number; failed: number }
export const shotUrl = (job: number, name: string) => `/autopilot/api/xbox/jobs/${job}/shot/${encodeURIComponent(name)}`;
export interface LiveChange { id: string; key: string; object?: string; label?: string; before: unknown; after: unknown; ok: boolean; error: string }
export interface LiveEntry { at: number; text: string; say: string; changes: LiveChange[]; kept: boolean; undone?: boolean }
export const captureUrl = (job: number, view: View) => `/autopilot/api/xbox/jobs/${job}/capture/${view}`;
export const videoUrl = (job: number) => `/autopilot/api/xbox/jobs/${job}/video`;
