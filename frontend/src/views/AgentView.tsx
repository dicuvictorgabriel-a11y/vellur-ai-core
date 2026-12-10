import { memo, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { ComboBox, InlineNotification, Select, SelectItem, TextInput } from "@carbon/react";
import {
  Add,
  ArrowLeft,
  ArrowRight,
  Attachment as AttachmentIcon,
  Checkmark,
  Close,
  Code,
  Devices,
  Document,
  Launch,
  Laptop,
  Mobile,
  Play,
  Renew,
  Send,
  StopFilled,
  Tablet,
  View,
  Warning,
} from "@carbon/icons-react";
import { api, uploadAttachment } from "../api/client";
import type { AgentBranches, AgentEvent, AgentReport, AgentTask, AgentToolsState, Attachment as AttachmentInfo, PreviewInfo, TaskQuality, TaskWorkflow } from "../api/types";
import { humanError, taskTitle } from "../attention";
import { EvidencePane } from "../components/Evidence";
import { Lightbox } from "../components/Lightbox";
import { LoadError, Loading } from "../components/Ui";
import { takeHandoff } from "../handoff";
import { useAsync } from "../hooks";
import { RUNNING_STATES as RUNNING, useLive } from "../live";
import { navigate, type Route } from "../router";
import { dateTime, errorMessage, FILE_ACCEPT, money, timeAgo } from "../utils";
import { CheckpointsCard, DeliveryCard } from "./agent/parts";
import { NowStatus, type LiveProcess } from "./agent/NowStatus";
import { XboxCard } from "./agent/XboxParts";

interface PendingAttachment extends AttachmentInfo {
  localName?: string;
}

const NEW_REPO = "__new_repository__";
const NEW_REPO_NAME = /^[A-Za-z0-9._-]{1,100}$/;

const REQUEST_TYPES: Array<[string, string]> = [
  ["development", "Development"],
  ["bug", "Bug fix"],
  ["feature", "Feature"],
  ["design", "UI / UX"],
  ["research", "Research"],
  ["3d", "3D"],
  ["creative", "Creative"],
  ["infrastructure", "Infrastructure"],
  ["analysis", "App analysis"],
  ["xbox", "Xbox game"],
];

export const MODEL_ROLES = [
  { id: "vellur-coder", name: "Coder", short: "Best for agent tasks", description: "Writes, edits and tests code. Start here." },
  { id: "vellur-max", name: "Max", short: "Strongest reasoning", description: "For unusually hard tasks." },
  { id: "vellur-chat", name: "Chat", short: "Cheapest", description: "Light questions and tiny edits." },
] as const;

const FAILED = new Set(["failed", "timeout", "over_budget"]);

export function AgentView({ route }: { route: Route }) {
  if (route.param === "new") return <NewRequest />;
  if (route.param) return <TaskWorkspace id={Number(route.param)} />;
  return <TaskList />;
}

/* ── Shared bits ─────────────────────────────────────────────────────────────────────────── */
export function stateTone(state?: string, outcome?: string | null): "ok" | "warn" | "bad" | "accent" | "" {
  const s = String(state || "");
  if (RUNNING.has(s)) return "ok";
  if (FAILED.has(s)) return "bad";
  if (s === "cancelled") return "";
  if (outcome && outcome !== "completed") return "warn";
  return "accent";
}

export function StatePill({ task }: { task: AgentTask }) {
  const s = String(task.state || "unknown");
  const running = RUNNING.has(s);
  const label = running ? "Running" : FAILED.has(s) ? "Failed" : s === "cancelled" ? "Stopped" : s === "done" ? "Finished" : s;
  return (
    <span className="n-chip">
      <span className={`n-dot is-${stateTone(s, task.outcome) || "muted"}${running ? " is-live" : ""}`} />
      {label}
    </span>
  );
}

export function useAttachments() {
  const [items, setItems] = useState<PendingAttachment[]>([]);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");
  const ref = useRef<HTMLInputElement>(null);
  const pick = async (files: FileList | null) => {
    if (!files?.length) return;
    setUploading(true);
    setError("");
    try {
      for (const file of Array.from(files)) {
        const uploaded = await uploadAttachment(file);
        setItems((list) => [...list, { ...uploaded, localName: file.name }]);
      }
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setUploading(false);
      if (ref.current) ref.current.value = "";
    }
  };
  const remove = (id: string) => setItems((list) => list.filter((x) => x.id !== id));
  const input = <input ref={ref} type="file" accept={FILE_ACCEPT} multiple hidden onChange={(e) => void pick(e.target.files)} />;
  const chips = items.length ? (
    <div className="ag-chips">
      {items.map((file) => (
        <span key={file.id} className="n-chip">
          <AttachmentIcon size={12} />
          {file.localName || file.name}
          <button type="button" aria-label={`Remove ${file.localName || file.name}`} onClick={() => remove(file.id)}>
            <Close size={12} />
          </button>
        </span>
      ))}
    </div>
  ) : null;
  return { items, setItems, uploading, error, open: () => ref.current?.click(), input, chips };
}

/* ── Task list ───────────────────────────────────────────────────────────────────────────── */
function TaskList() {
  const live = useLive();
  const agent = useAsync(() => api.agent(), []);
  const [filter, setFilter] = useState<"all" | "running" | "review" | "failed">("all");
  const [q, setQ] = useState("");
  const tasks = agent.data?.tasks ?? live.agent?.tasks ?? [];
  const count = {
    running: tasks.filter((t) => RUNNING.has(String(t.state))).length,
    review: tasks.filter((t) => t.state === "done" && Number(t.files_changed || 0) > 0 && !t.pr_url).length,
    failed: tasks.filter((t) => FAILED.has(String(t.state))).length,
  };
  const shown = tasks.filter((t) => {
    const s = String(t.state);
    if (filter === "running" && !RUNNING.has(s)) return false;
    if (filter === "review" && !(s === "done" && Number(t.files_changed || 0) > 0 && !t.pr_url)) return false;
    if (filter === "failed" && !FAILED.has(s)) return false;
    const needle = q.trim().toLowerCase();
    return !needle || `${t.prompt} ${t.repo}`.toLowerCase().includes(needle);
  });

  return (
    <div className="nova-view">
      <header className="ag-head">
        <div>
          <span className="n-eyebrow"><span className="mc-rule" />Agent</span>
          <h1 className="n-title">Coding tasks</h1>
          <p className="n-sub">Each task runs in an isolated copy of the repository. You review, publish and install.</p>
        </div>
        <button type="button" className="n-btn is-primary" onClick={() => navigate("agent/new")}>
          <Add size={16} /> New task
        </button>
      </header>
      <div className="ag-toolbar">
        <div className="n-seg" role="tablist" aria-label="Filter tasks">
          {([
            ["all", `All · ${tasks.length}`],
            ["running", `Running · ${count.running}`],
            ["review", `To review · ${count.review}`],
            ["failed", `Failed · ${count.failed}`],
          ] as const).map(([id, label]) => (
            <button key={id} type="button" role="tab" aria-selected={filter === id} onClick={() => setFilter(id)}>
              {label}
            </button>
          ))}
        </div>
        <input className="n-field ag-search" placeholder="Search tasks" aria-label="Search tasks" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      {!agent.data?.github_token_set && agent.data ? (
        <p className="ag-hint"><Warning size={16} /> GitHub is not connected, so tasks cannot be published. Connect it in Projects.</p>
      ) : null}
      {agent.error ? <LoadError message={agent.error} onRetry={agent.reload} /> : null}
      {agent.loading && !agent.data ? <Loading label="Loading tasks" /> : null}
      <section className="n-panel ag-list">
        {!agent.loading && shown.length === 0 ? (
          <p className="n-empty-line">{tasks.length ? "No task matches this filter." : "No tasks yet. Describe a change and let the agent work."}</p>
        ) : null}
        <ul className="n-list">
          {shown.map((t) => (
            <li key={t.id}>
              <a className="n-row ag-row" href={`#/agent/${t.id}`}>
                <span className={`n-dot is-${stateTone(t.state, t.outcome) || "muted"}${RUNNING.has(String(t.state)) ? " is-live" : ""}`} />
                <span className="n-row-main">
                  <strong>{taskTitle(t)}</strong>
                  <small>
                    #{t.id} · {t.repo || "empty workspace"} · {FAILED.has(String(t.state)) ? humanError(t) : `${t.state}${t.files_changed ? ` · ${t.files_changed} files` : ""}`}
                  </small>
                </span>
                <span className="n-row-end">
                  {t.pr_url ? <span className="n-chip">PR open</span> : null}
                  {t.outcome ? <span className="n-chip">{t.outcome}</span> : null}
                  <span className="ag-when">{timeAgo(t.updated)}</span>
                  <ArrowRight size={16} />
                </span>
              </a>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

/* ── New task: describe first, details second ───────────────────────────────────────────── */
interface RepoChoice {
  value: string;
  label: string;
  detail?: string;
}

/** New Request: the one entry point for delegating work. Creates a Service Desk ticket and starts its first execution. */
export function NewRequest() {
  const live = useLive();
  const projects = useAsync(() => api.projects(), []);
  const repos = useAsync(() => api.repos(), []);
  const llm = useAsync(() => api.llm(), []);
  const [handoff] = useState(() => takeHandoff("task"));
  const [prompt, setPrompt] = useState(handoff?.text ?? "");
  const [repo, setRepo] = useState(handoff?.repo ?? "");
  const [repoTouched, setRepoTouched] = useState(Boolean(handoff?.repo));
  const [base, setBase] = useState("");
  const [branchManual, setBranchManual] = useState(false);
  const [branches, setBranches] = useState<AgentBranches | null>(null);
  const [branchAsked, setBranchAsked] = useState(false);
  const [branchLoading, setBranchLoading] = useState(false);
  const [model, setModel] = useState("vellur-coder");
  const [modelTouched, setModelTouched] = useState(false);
  const [rtype, setRtype] = useState("development");
  const [title, setTitle] = useState("");
  const [acceptance, setAcceptance] = useState("");
  const [priority, setPriority] = useState("normal");
  const [budget, setBudget] = useState("");
  const [visual, setVisual] = useState(false);
  const [criticEnabled, setCriticEnabled] = useState(false);
  const [criticTarget, setCriticTarget] = useState("");
  const [criticBudget, setCriticBudget] = useState("0.03");
  const criticModels = useAsync(() => criticEnabled ? api.criticModels() : Promise.resolve({ models: [] }), [criticEnabled]);
  const criticReady = !criticEnabled || (Boolean(criticModels.data?.models.some((m) => m.target === criticTarget))
    && Number(criticBudget) > 0 && Number(criticBudget) <= 1);
  const [target, setTarget] = useState("");
  const [authorized, setAuthorized] = useState(false);
  const [webAnalysis, setWebAnalysis] = useState(false);
  const [expected, setExpected] = useState("");
  const [toolState, setToolState] = useState<AgentToolsState | null>(null);
  const [newRepoName, setNewRepoName] = useState("");
  const [newRepoPrivate, setNewRepoPrivate] = useState(true);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [busy, setBusy] = useState(false);
  const [busyText, setBusyText] = useState("Submitting…");
  const [error, setError] = useState("");
  const att = useAttachments();
  const agent = live.agent;

  const choices = useMemo<RepoChoice[]>(() => {
    const seen = new Set<string>();
    const rows: RepoChoice[] = [];
    const add = (value?: string, detail?: string) => {
      const clean = (value || "").trim();
      if (!clean || seen.has(clean)) return;
      seen.add(clean);
      rows.push({ value: clean, label: clean, detail });
    };
    rows.push({ value: NEW_REPO, label: "New repository…", detail: "create it on GitHub" });
    add(projects.data?.self_repo, "NOVA itself");
    projects.data?.projects?.forEach((p) => add(p.repo, `${p.tasks} task${p.tasks === 1 ? "" : "s"}`));
    repos.data?.repos?.forEach((r) => add(r.name, r.private ? "private" : "GitHub"));
    rows.push({ value: "", label: "Empty workspace (no repository)", detail: "cannot be published" });
    return rows;
  }, [projects.data, repos.data]);

  // Sensible default: the repository used most recently, else NOVA's own repository.
  useEffect(() => {
    if (repoTouched || repo) return;
    const recent = [...(agent?.tasks ?? [])].sort((a, b) => Number(b.updated || 0) - Number(a.updated || 0)).find((t) => t.repo)?.repo;
    const fallback = recent || projects.data?.self_repo || "";
    if (fallback) setRepo(fallback);
  }, [agent, projects.data, repoTouched, repo]);

  useEffect(() => {
    if (!branchAsked) return;
    if (!/^[^/\s]+\/[^/\s]+$/.test(repo)) {
      setBranches(null);
      return;
    }
    let active = true;
    const timer = window.setTimeout(() => {
      setBranchLoading(true);
      api
        .branches(repo)
        .then((result) => active && setBranches(result))
        .catch(() => active && setBranches(null))
        .finally(() => active && setBranchLoading(false));
    }, 300);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [repo, branchAsked]);

  // REA's availability is asked for only when the owner picks an analysis request, or an Xbox game that first studies
  // an existing game the owner may analyse (REA composes with Xbox requests; docs/GAMECRAFT.md).
  const [xboxStudy, setXboxStudy] = useState(false);
  const analysis = rtype === "analysis" || (rtype === "xbox" && xboxStudy);
  useEffect(() => {
    if (!analysis || toolState) return;
    let active = true;
    api.agentTools().then((r) => active && setToolState(r)).catch(() => active && setToolState({ settings: { agent_tools_rea: true, agent_tools_rea_web: false }, tools: [], error: "Tool status unavailable." }));
    return () => {
      active = false;
    };
  }, [analysis, toolState]);
  const rea = toolState?.tools.find((x) => x.id === "rea");
  const reaBlocked = analysis && toolState ? (!toolState.settings.agent_tools_rea ? "REA analysis is turned off in Tools." : rea && !rea.installed ? "REA is not installed in the agent image yet." : "") : "";
  const webAllowed = Boolean(toolState?.settings.agent_tools_rea_web && rea?.capabilities.find((c) => c.id === "web")?.status === "available");
  const analysisReady = !analysis || (target.trim().length > 0 && authorized && !reaBlocked);
  const creatingRepo = repo === NEW_REPO;
  const newRepoValid = NEW_REPO_NAME.test(newRepoName.trim()) && ![".", ".."].includes(newRepoName.trim());
  const repoReady = !creatingRepo || newRepoValid;

  const roleStatus = (role: string) => {
    if (llm.loading || llm.error) return { tone: "", text: llm.loading ? "Checking…" : "Unknown" };
    const usable = (llm.data?.effective?.[role] || []).filter((t) => t.usable);
    return usable.length ? { tone: "ok", text: "Ready" } : { tone: "warn", text: "No endpoint" };
  };

  const create = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!prompt.trim() || !analysisReady || !repoReady || !criticReady) return;
    setBusy(true);
    setError("");
    try {
      let repoName = repo.trim();
      if (creatingRepo) {
        // Created first; if the request then fails, the new repository stays selected and is not created twice.
        setBusyText("Creating the repository on GitHub…");
        const made = await api.createRepo(newRepoName.trim(), newRepoPrivate);
        repoName = made.repo.name;
        setRepo(repoName);
        setRepoTouched(true);
        repos.reload();
      }
      setBusyText("Submitting…");
      const ticket = await api.createTicket({
        description: prompt.trim(),
        title: title.trim(),
        type: rtype,
        model: modelTouched ? model : "",
        repo: repoName,
        project: repoName,
        base: base.trim(),
        priority,
        acceptance: acceptance.trim(),
        budget_usd: Number(budget) || 0,
        visual_inspection: visual,
        ...(criticEnabled ? { visual_critic: { enabled: true, target: criticTarget,
          allowed_targets: [criticTarget], budget_usd: Number(criticBudget) } } : {}),
        attachments: att.items.map((x) => x.id),
        ...(analysis
          ? { analysis_target: target.trim(), analysis_authorized: authorized, analysis_web: webAllowed && webAnalysis, expected_output: expected.trim() }
          : {}),
      });
      att.setItems([]);
      live.refresh();
      navigate(`desk/${ticket.id}`);
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy(false);
    }
  };

  const selected = choices.find((c) => c.value === repo) ?? (repo ? { value: repo, label: repo } : choices[choices.length - 1]);

  return (
    <form className="nova-view ag-new" onSubmit={create}>
      <header className="ag-head">
        <div>
          <button type="button" className="ag-back" onClick={() => navigate("desk")}><ArrowLeft size={16} /> Service Desk</button>
          <h1 className="n-title">New request</h1>
          <p className="n-sub">Describe the outcome you want. NOVA chooses the agent and sensible defaults; you review the result.</p>
        </div>
      </header>
      {handoff?.source ? <p className="ag-hint"><Checkmark size={16} /> Brought over from {handoff.source}. Review it before starting.</p> : null}
      {error ? <InlineNotification kind="error" lowContrast title="Task not created" subtitle={error} hideCloseButton /> : null}
      {agent && !agent.available ? (
        <InlineNotification kind="warning" lowContrast title="Agent unavailable" subtitle={agent.why || "The agent runner is unavailable."} hideCloseButton />
      ) : null}
      <div className="ag-new-grid">
        <section className="n-panel ag-new-main">
          <div className="ag-types" role="radiogroup" aria-label="Request type">
            {REQUEST_TYPES.map(([id, label]) => (
              <button key={id} type="button" role="radio" aria-checked={rtype === id} className={`n-chip ag-type${rtype === id ? " is-on" : ""}`}
                onClick={() => { setRtype(id); if (!modelTouched) setModel(id === "research" ? "vellur-max" : "vellur-coder"); }}>
                {label}
              </button>
            ))}
          </div>
          <label className="ag-label" htmlFor="task-prompt">What would you like NOVA to do?</label>
          <textarea
            id="task-prompt"
            className="ag-prompt"
            placeholder="e.g. Fix the flaky checkout test, explain the root cause, and run the tests before reporting."
            rows={8}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            required
          />
          {rtype === "xbox" ? (
            <label className="ag-check">
              <input id="req-xbox-study" type="checkbox" checked={xboxStudy} onChange={(e) => setXboxStudy(e.target.checked)} />
              <span>Study an existing game first with REA (optional): for a port or a game inspired by one you may analyse. The result is still original native code.</span>
            </label>
          ) : null}
          {analysis ? (
            <fieldset className="ag-analysis n-quiet" aria-label="Application analysis">
              <legend className="ag-label">Analysis with REA</legend>
              {reaBlocked ? <InlineNotification kind="warning" lowContrast title="Analysis unavailable" subtitle={reaBlocked} hideCloseButton /> : null}
              <TextInput
                id="req-analysis-target"
                labelText="What to analyse"
                placeholder="A path in the repository, an attached file (.asar, .zip, .tgz) or an https:// address"
                helperText="Attached files arrive in .vellur/attachments/. Use files and sites you own or may analyse."
                value={target}
                maxLength={600}
                onChange={(e) => setTarget(e.target.value)}
              />
              <label className="ag-check">
                <input id="req-analysis-auth" type="checkbox" checked={authorized} onChange={(e) => setAuthorized(e.target.checked)} />
                <span>I own this target or I am authorized to analyse it. No credential extraction, licence or DRM bypass.</span>
              </label>
              <label className={`ag-check${webAllowed ? "" : " is-off"}`}>
                <input id="req-analysis-web" type="checkbox" checked={webAllowed && webAnalysis} disabled={!webAllowed} onChange={(e) => setWebAnalysis(e.target.checked)} />
                <span>
                  Allow opening the target in an isolated browser (runs its code; no access to your browser or accounts).
                  {webAllowed ? null : <small> Off: enable it in Tools first.</small>}
                </span>
              </label>
              <label className="ag-label" htmlFor="req-expected">Expected output (optional)</label>
              <textarea id="req-expected" className="n-field ag-accept" rows={2} placeholder="e.g. a report of how the editor works, then an original version of it in this project" value={expected} onChange={(e) => setExpected(e.target.value)} />
            </fieldset>
          ) : null}
          {att.error ? <InlineNotification kind="error" lowContrast title="Upload failed" subtitle={att.error} hideCloseButton /> : null}
          {att.chips}
          <div className="ag-prompt-bar">
            {att.input}
            <button type="button" className="n-btn is-ghost is-sm" disabled={att.uploading} onClick={att.open}>
              <AttachmentIcon size={16} /> {att.uploading ? "Uploading…" : "Attach files"}
            </button>
            <button type="button" className="n-btn is-ghost is-sm" aria-pressed={visual} onClick={() => setVisual(!visual)}>
              <View size={16} /> Visual inspection {visual ? "on" : "off"}
            </button>
          </div>
        </section>

        <aside className="n-panel ag-new-side">
          <div className="ag-field">
            <ComboBox<RepoChoice>
              id="task-repo"
              titleText="Repository"
              placeholder="Search your repositories"
              items={choices}
              itemToString={(item) => (item ? item.label : "")}
              itemToElement={(item: RepoChoice) => (
                <span className="ag-repo-opt"><span>{item.label}</span>{item.detail ? <small>{item.detail}</small> : null}</span>
              )}
              selectedItem={selected}
              allowCustomValue
              shouldFilterItem={({ item, inputValue }: { item: RepoChoice; inputValue: string | null }) =>
                item.value === NEW_REPO || !inputValue || item.label.toLowerCase().includes(inputValue.toLowerCase())
              }
              onChange={({ selectedItem, inputValue }: { selectedItem?: RepoChoice | null; inputValue?: string | null }) => {
                setRepoTouched(true);
                setBase("");
                if (selectedItem) setRepo(selectedItem.value);
                else if (inputValue !== undefined && inputValue !== null) setRepo(inputValue.trim());
              }}
              helperText={repos.error ? "GitHub list unavailable — type owner/name." : "Type to search, enter owner/name, or create a new one."}
            />
            {creatingRepo ? (
              <div className="ag-newrepo n-quiet">
                <TextInput
                  id="req-new-repo"
                  labelText="Name of the new repository"
                  placeholder="e.g. my-new-site"
                  value={newRepoName}
                  maxLength={100}
                  invalid={Boolean(newRepoName.trim()) && !newRepoValid}
                  invalidText="Use letters, digits, '-', '_' or '.'"
                  helperText="Created in your GitHub account with a README when you submit."
                  onChange={(e) => setNewRepoName(e.target.value.replace(/\s+/g, "-"))}
                />
                <label className="ag-check">
                  <input id="req-new-repo-private" type="checkbox" checked={newRepoPrivate} onChange={(e) => setNewRepoPrivate(e.target.checked)} />
                  <span>Private (only you can see it)</span>
                </label>
                {repos.data && !repos.data.github_token_set ? <p className="ag-small ag-need">Save a GitHub token in Settings first.</p> : null}
              </div>
            ) : null}
          </div>

          <fieldset className="ag-roles">
            <legend className="ag-label">Model</legend>
            {MODEL_ROLES.map((role) => {
              const st = roleStatus(role.id);
              return (
                <label key={role.id} className={`ag-role n-control${model === role.id ? " is-on" : ""}`}>
                  <input type="radio" name="task-model" value={role.id} checked={model === role.id} onChange={() => { setModel(role.id); setModelTouched(true); }} />
                  <span className="ag-role-main">
                    <strong>{role.name}{role.id === "vellur-coder" ? <em>recommended</em> : null}</strong>
                    <small>{role.description}</small>
                  </span>
                  <span className={`ag-role-st is-${st.tone}`}><span className={`n-dot ${st.tone ? `is-${st.tone}` : ""}`} />{st.text}</span>
                </label>
              );
            })}
          </fieldset>

          <fieldset className="ag-field">
            <legend className="ag-label">Visual judge</legend>
            <label className="ag-small">
              <input type="checkbox" checked={criticEnabled} onChange={(e) => setCriticEnabled(e.target.checked)} />
              Enable experimental visual review for this request
            </label>
            {criticEnabled ? <>
              <Select id="critic-model" labelText="Visual reviewer" value={criticTarget}
                onChange={(e) => setCriticTarget(e.target.value)}
                helperText={criticModels.loading ? "Loading available models…" : "This separately permits the selected model to review screenshots."}>
                <SelectItem value="" text="Choose a vision model" />
                {(criticModels.data?.models || []).map((m) => <SelectItem key={m.target} value={m.target} text={m.target} />)}
              </Select>
              {criticModels.error ? <p role="alert" className="ag-small">Could not load visual models. Try disabling and enabling the judge.</p> : null}
              {!criticModels.loading && !criticModels.error && !criticModels.data?.models.length ?
                <p className="ag-small">Configure a vision model and its pricing in <a href="#/models">Models</a>.</p> : null}
              <TextInput id="critic-budget" labelText="Visual review allowance (USD)" inputMode="decimal"
                value={criticBudget} onChange={(e) => setCriticBudget(e.target.value)}
                invalid={!(Number(criticBudget) > 0 && Number(criticBudget) <= 1)} invalidText="Enter an amount above 0 and up to 1 USD." />
              <p className="ag-small">Up to three background assessments. The execution model remains selected above.
                Provider charges can differ from the reserved estimate.</p>
            </> : null}
          </fieldset>

          <button type="button" className="ag-advanced" aria-expanded={showAdvanced} onClick={() => setShowAdvanced(!showAdvanced)}>
            {showAdvanced ? "Hide" : "Show"} advanced options
          </button>
          {showAdvanced ? (
            <div className="ag-field">
              <TextInput id="req-title" labelText="Title (optional)" placeholder="Taken from the first line when empty" value={title} onChange={(e) => setTitle(e.target.value)} />
              <div className="ag-adv-row">
                <Select id="req-priority" labelText="Priority" value={priority} onChange={(e) => setPriority(e.target.value)}>
                  {["low", "normal", "high", "urgent"].map((p) => <SelectItem key={p} value={p} text={p} />)}
                </Select>
                <TextInput id="req-budget" labelText="Budget (USD, optional)" placeholder="no limit" inputMode="decimal" value={budget} onChange={(e) => setBudget(e.target.value)} />
              </div>
              <label className="ag-label" htmlFor="req-acceptance">Acceptance criteria (optional)</label>
              <textarea id="req-acceptance" className="n-field ag-accept" rows={3} placeholder="How will you judge the result? e.g. works on iPhone, tests pass, Lighthouse ≥ 90" value={acceptance} onChange={(e) => setAcceptance(e.target.value)} />
              <Select
                id="task-base"
                labelText="Base branch"
                onFocus={() => setBranchAsked(true)}
                value={branchManual ? "__manual__" : base}
                onChange={(e) => {
                  if (e.target.value === "__manual__") {
                    setBranchManual(true);
                    setBase("");
                  } else {
                    setBranchManual(false);
                    setBase(e.target.value);
                  }
                }}
                helperText={branchLoading ? "Loading branches…" : branches ? `${branches.branches.length} branches` : "Default branch unless you choose another."}
              >
                <SelectItem value="" text={branches?.default ? `Default (${branches.default})` : "Default branch"} />
                {(branches?.branches || []).filter((b) => b !== branches?.default).map((b) => (
                  <SelectItem key={b} value={b} text={b} />
                ))}
                <SelectItem value="__manual__" text="Other branch…" />
              </Select>
              {branchManual ? (
                <TextInput id="task-base-manual" labelText="Branch name" placeholder={branches?.default || "main"} value={base} onChange={(e) => setBase(e.target.value)} />
              ) : null}
              <p className="ag-small">
                Limits: {(agent?.max_minutes as number | undefined) ?? "—"} min and {money(agent?.max_usd as number | undefined)} per task.
                Exact models per role are set in <a href="#/models">Models</a>.
              </p>
            </div>
          ) : null}

          <button type="submit" className="n-btn is-primary ag-start" disabled={busy || !prompt.trim() || !analysisReady || !repoReady || !criticReady}>
            <Play size={16} /> {busy ? busyText : "Submit request"}
          </button>
          {analysis && !analysisReady && !reaBlocked ? <p className="ag-small ag-need">Add what to analyse and confirm that you are authorized.</p> : null}
          <p className="ag-small">{creatingRepo ? <>Creates a new {newRepoPrivate ? "private" : "public"} repository{newRepoValid ? <> <b>{newRepoName.trim()}</b></> : null} on GitHub, then starts the work there.</> : repo ? <>Works on <b>{repo}</b>{base ? ` · ${base}` : ""}.</> : "Empty workspace: the result cannot become a pull request."}</p>
        </aside>
      </div>
    </form>
  );
}

/** Events shown first (the newest), and the most kept in memory; older ones load on request. */
const EVENTS_TAIL = 200;
const EVENTS_KEEP = 800;

/* ── Unified task workspace ──────────────────────────────────────────────────────────────── */
export type Tab = "overview" | "activity" | "evidence" | "changes" | "preview" | "delivery";

/** Everything one execution needs on screen: record, delivery, checkpoints, live events, report and screenshots. */
export function useTaskData(id: number | null) {
  const tid = id ?? 0;
  const task = useAsync(() => (tid ? api.task(tid) : Promise.resolve(null as unknown as AgentTask)), [tid]);
  const delivery = useAsync(() => (tid ? api.delivery(tid) : Promise.resolve(null as unknown as import("../api/types").Delivery)), [tid]);
  const cps = useAsync(() => (tid ? api.checkpoints(tid) : Promise.resolve({ checkpoints: [] })), [tid]);
  const [events, setEvents] = useState<AgentEvent[]>([]);
  const [earlier, setEarlier] = useState(false);
  const [shotNames, setShotNames] = useState<string[]>([]);
  const [live, setLive] = useState<LiveProcess[]>([]);
  const [previewModified, setPreviewModified] = useState<number | null>(null);
  const [eventError, setEventError] = useState("");
  const cursorRef = useRef(0);
  const eventsRef = useRef<AgentEvent[]>([]);
  const putEvents = (next: AgentEvent[]) => {
    eventsRef.current = next;
    setEvents(next);
  };
  useEffect(() => {
    cursorRef.current = 0;
    putEvents([]);
    setEarlier(false);
    setShotNames([]);
    setPreviewModified(null);
  }, [tid]);

  // Screenshot names are kept apart from the bounded event list, so trimming old events never hides a screenshot.
  const noteShots = (list: AgentEvent[]) => {
    const names = list
      .filter((e) => e.kind === "shot" && (e.data as Record<string, unknown> | undefined)?.name)
      .map((e) => String((e.data as Record<string, unknown>).name));
    if (names.length) setShotNames((cur) => [...cur, ...names.filter((n) => !cur.includes(n))]);
  };

  // Events: the page starts from the newest EVENTS_TAIL events and then fetches only new ones; at most EVENTS_KEEP are
  // kept in memory (older ones load on request). Long tasks have thousands of events, and keeping them all crashed
  // phone browsers. Polling stops when the run ends and pauses while the page is hidden.
  useEffect(() => {
    if (!tid) return;
    let active = true;
    let timer: number | undefined;
    const onVisible = () => {
      if (!document.hidden) {
        document.removeEventListener("visibilitychange", onVisible);
        void pull();
      }
    };
    const pull = async () => {
      const cursor = cursorRef.current;
      try {
        const result = cursor ? await api.taskEvents(tid, cursor) : await api.taskEventsTail(tid, EVENTS_TAIL);
        if (!active) return;
        const fresh = result.events as unknown as AgentEvent[];
        const procs = (result.task as { activity?: LiveProcess[] } | undefined)?.activity;
        setLive(Array.isArray(procs) ? procs : []);
        setPreviewModified((result.task as AgentTask | undefined)?.preview_modified ?? null);
        if (!cursor) {
          setEarlier(Boolean((result as { earlier?: boolean }).earlier));
          // A task with no events yet keeps the cursor at 0 and asks for the tail again (same result: new events).
        }
        if (fresh.length) {
          noteShots(fresh);
          const current = eventsRef.current;
          const seen = new Set(current.map((e) => e.id));
          const next = [...current, ...fresh.filter((e) => !seen.has(e.id))];
          if (next.length > EVENTS_KEEP) setEarlier(true);
          putEvents(next.length > EVENTS_KEEP ? next.slice(next.length - EVENTS_KEEP) : next);
          cursorRef.current = Number(fresh[fresh.length - 1]?.id ?? cursor);
        }
        setEventError("");
        const more = cursor > 0 && (result as { has_more?: boolean }).has_more;
        if (more) timer = window.setTimeout(pull, 50);
        else if (RUNNING.has(String(result.task?.state))) {
          if (document.hidden) document.addEventListener("visibilitychange", onVisible);
          else timer = window.setTimeout(pull, 2500);
        } else if (RUNNING.has(String(task.data?.state))) task.reload();
      } catch (reason) {
        if (active) setEventError(errorMessage(reason));
      }
    };
    void pull();
    return () => {
      active = false;
      document.removeEventListener("visibilitychange", onVisible);
      if (timer) window.clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tid, task.data?.state]);

  const [loadingEarlier, setLoadingEarlier] = useState(false);
  const loadEarlier = async () => {
    const first = eventsRef.current[0]?.id;
    if (!tid || !first || loadingEarlier) return;
    setLoadingEarlier(true);
    try {
      const result = await api.taskEventsTail(tid, EVENTS_TAIL, Number(first));
      const older = result.events as unknown as AgentEvent[];
      noteShots(older);
      const current = eventsRef.current;
      const seen = new Set(current.map((e) => e.id));
      putEvents([...older.filter((e) => !seen.has(e.id)), ...current]);
      setEarlier(result.earlier);
    } catch (reason) {
      setEventError(errorMessage(reason));
    } finally {
      setLoadingEarlier(false);
    }
  };

  const report = useMemo<AgentReport | null>(() => {
    const explicit = task.data?.report;
    if (explicit && Object.keys(explicit).length) return explicit;
    const event = [...events].reverse().find((e) => e.kind === "report");
    return event?.data ? (event.data as unknown as AgentReport) : null;
  }, [task.data?.report, events]);

  const shots = shotNames;
  const shotSrc = (name: string) => `/autopilot/api/agent/tasks/${tid}/shots/${encodeURIComponent(name)}`;
  const reloadAll = () => {
    task.reload();
    delivery.reload();
    cps.reload();
  };
  return { task, delivery, cps, events, earlier, loadEarlier, loadingEarlier, live, previewModified, eventError, report, shots, shotSrc, reloadAll };
}

function TaskWorkspace({ id }: { id: number }) {
  const live = useLive();
  const { task, delivery, cps, events, earlier, loadEarlier, loadingEarlier, live: procs, previewModified, eventError, report, shots, shotSrc, reloadAll } = useTaskData(id);
  const [tab, setTab] = useState<Tab | null>(null);
  const [zoom, setZoom] = useState<{ url: string; caption: string } | null>(null);
  useEffect(() => setTab(null), [id]);
  const state = String(task.data?.state || "");
  const running = RUNNING.has(state);
  const activeTab: Tab = tab ?? (running ? "activity" : "overview");
  // Pick the opening tab once per task; later state changes never move the owner to another tab.
  useEffect(() => {
    if (tab === null && task.data) setTab(RUNNING.has(String(task.data.state)) ? "activity" : "overview");
  }, [tab, task.data]);

  if (task.loading && !task.data) return <Loading label="Loading task" />;
  if (task.error) return <LoadError message={task.error} onRetry={task.reload} />;
  const t = task.data!;
  const refresh = () => {
    reloadAll();
    live.refresh();
  };
  const files = report?.files ?? [];
  const tabs: Array<[Tab, string, ReactNode?]> = [
    ["overview", "Overview"],
    ["activity", "Activity", earlier ? `${events.length}+` : events.length],
    ...(t.tools?.includes("rea") ? ([["evidence", "Evidence"]] as Array<[Tab, string]>) : []),
    ["changes", "Changes", t.files_changed || files.length || undefined],
    ["preview", "Preview", shots.length || undefined],
    ["delivery", "Delivery"],
  ];

  return (
    <div className="nova-view ws">
      <header className="ws-head">
        <button type="button" className="ag-back" onClick={() => navigate("desk")}><ArrowLeft size={16} /> Service Desk · execution #{id}</button>
        <h1 className="ws-title">{taskTitle(t)}</h1>
        <div className="ws-meta">
          <StatePill task={t} />
          {t.outcome ? <span className="n-chip"><span className={`n-dot is-${t.outcome === "completed" ? "ok" : "warn"}`} />Outcome: {t.outcome}</span> : null}
          <span className="ws-meta-text">{t.repo || "empty workspace"}{t.base ? ` · ${t.base}` : ""} · {t.effective_model || t.model || "model"} · {money(t.cost_usd)}</span>
        </div>
        <Lifecycle task={t} stages={delivery.data?.stages} />
        <NowStatus task={t} events={events} live={procs} />
      </header>

      <div className="ws-grid">
        <div className="ws-main">
          <div className="n-tabs ws-tabs" role="tablist" aria-label="Task sections">
            {tabs.map(([key, label, count]) => (
              <button key={key} type="button" role="tab" aria-selected={activeTab === key} onClick={() => setTab(key)}>
                {label}
                {count ? <span className="n-count">{count}</span> : null}
              </button>
            ))}
          </div>
          {eventError ? <InlineNotification kind="warning" lowContrast title="Event stream" subtitle={eventError} hideCloseButton /> : null}

          <div className="ws-body" role="tabpanel">
            {activeTab === "overview" ? (
              <Overview task={t} report={report} events={events} shots={shots} shotSrc={shotSrc} onZoom={setZoom} onTab={setTab} />
            ) : null}
            {activeTab === "activity" ? <ActivityFeed events={events} running={running} earlier={earlier} onLoadEarlier={loadEarlier} loadingEarlier={loadingEarlier} /> : null}
            {activeTab === "evidence" ? <EvidencePane id={id} /> : null}
            {activeTab === "changes" ? <Changes id={id} files={files} /> : null}
            {activeTab === "preview" ? <PreviewPane id={id} modified={previewModified} shots={shots} shotSrc={shotSrc} onZoom={setZoom} /> : null}
            {activeTab === "delivery" ? <DeliveryPane task={t} delivery={delivery} onChanged={refresh} onReview={() => setTab("changes")} /> : null}
          </div>

          <FollowUp task={t} running={running} onSent={refresh} />
        </div>

        <aside className="ws-side">
          <Inspector task={t} running={running} onChanged={refresh} />
          <section className="n-panel ws-card">
            <CheckpointsCard
              cps={cps}
              onSave={() => {
                const label = window.prompt("Name this checkpoint:", "Good version");
                if (label !== null) void api.saveCheckpoint(id, label).then(refresh).catch((e) => window.alert(errorMessage(e)));
              }}
              onRestore={(cid, label) => {
                if (window.confirm(`Return the project to “${label}”?\n\nThe current state is saved as a checkpoint first.`)) {
                  void api.restoreCheckpoint(id, cid).then(refresh).catch((e) => window.alert(errorMessage(e)));
                }
              }}
            />
          </section>
        </aside>
      </div>
      {zoom ? <Lightbox url={zoom.url} caption={zoom.caption} onClose={() => setZoom(null)} /> : null}
    </div>
  );
}

/** Process state first, then what is confirmed about the delivery. Unconfirmed stages are shown as unknown. */
export function Lifecycle({ task, stages }: { task: AgentTask; stages?: Array<{ key: string; label: string; status: string }> }) {
  const s = String(task.state || "");
  const run = RUNNING.has(s) ? "current" : FAILED.has(s) ? "failed" : s === "cancelled" ? "skipped" : "done";
  const steps: Array<{ key: string; label: string; status: string }> = [
    { key: "run", label: RUNNING.has(s) ? "Running" : FAILED.has(s) ? "Run failed" : s === "cancelled" ? "Stopped" : "Run finished", status: run },
    ...(stages ?? []).map((st) => ({ key: st.key, label: st.label, status: st.status })),
  ];
  let seenPending = false;
  return (
    <ol className="ws-life" aria-label="Task lifecycle">
      {steps.map((st) => {
        let cls = st.status === "untracked" ? "skipped" : st.status;
        if (cls === "pending" && !seenPending) {
          seenPending = true;
          cls = "next";
        }
        return (
          <li key={st.key} className={`is-${cls}`} title={st.status}>
            <span className="ws-life-mark">{cls === "done" ? <Checkmark size={12} /> : cls === "failed" ? <Close size={12} /> : null}</span>
            {st.label}
          </li>
        );
      })}
    </ol>
  );
}

export function Overview({
  task,
  report,
  events,
  shots,
  shotSrc,
  onZoom,
  onTab,
  showPrompt: showPromptCard = true,
}: {
  showPrompt?: boolean;
  task: AgentTask;
  report: AgentReport | null;
  events: AgentEvent[];
  shots: string[];
  shotSrc: (n: string) => string;
  onZoom: (z: { url: string; caption: string }) => void;
  onTab: (t: Tab) => void;
}) {
  const [showPrompt, setShowPrompt] = useState(String(task.prompt || "").length < 360);
  const s = String(task.state || "");
  const tests = report?.tests ?? [];
  const okStatus = (x: { status?: string; exit: number }) => (x.status ? ["passed", "completed", "ok", "success"].includes(x.status) && x.exit === 0 : x.exit === 0);
  const passed = tests.filter(okStatus).length;
  const failed = tests.length - passed;
  const latest = events.filter((e) => e.kind !== "tool" || (e.data as Record<string, unknown> | undefined)?.title).slice(-3);
  // Native Xbox games run on the console, not in a browser preview (docs/XBOX.md).
  const isXbox = !!task.workflow && "class" in task.workflow && (task.workflow as TaskWorkflow).class === "xbox_game";
  return (
    <div className="ws-overview">
      <section className={`n-panel ws-card ws-result is-${stateTone(task.state, task.outcome) || "muted"}`}>
        <span className="n-eyebrow">Result</span>
        {RUNNING.has(s) ? (
          <p className="ws-result-text">The agent is still working. Follow it in <button type="button" className="ws-link" onClick={() => onTab("activity")}>Activity</button>; the result appears here when the run ends.</p>
        ) : FAILED.has(s) ? (
          <>
            <p className="ws-result-text">{humanError(task)}.</p>
            {task.error ? <details className="ws-details"><summary>Technical details</summary><pre className="n-quiet">{String(task.error)}</pre></details> : null}
          </>
        ) : (
          <p className="ws-result-text">{report?.why || task.why || "No judgement recorded for this run."}</p>
        )}
        {report?.sections?.not_done ? (
          <div className="ws-notdone"><Warning size={16} /><div><b>Not done</b><p>{report.sections.not_done}</p></div></div>
        ) : null}
        {report?.errors?.length ? (
          <details className="ws-details"><summary>{report.errors.length} reported error{report.errors.length === 1 ? "" : "s"}</summary><pre className="n-quiet">{report.errors.join("\n")}</pre></details>
        ) : null}
        <div className="ws-quick">
          {task.files_changed ? <button type="button" className="n-btn is-sm" onClick={() => onTab("changes")}><Code size={16} /> Review {task.files_changed} changed files</button> : null}
          {isXbox ? null : <button type="button" className="n-btn is-sm" onClick={() => onTab("preview")}><Devices size={16} /> Open preview</button>}
          {task.can_publish ? <button type="button" className="n-btn is-sm is-primary" onClick={() => onTab("delivery")}><Launch size={16} /> Publish…</button> : null}
        </div>
      </section>

      {task.workflow && "class" in task.workflow ? <WorkflowCard w={task.workflow as TaskWorkflow} /> : null}

      {isXbox ? <XboxCard taskId={task.id} running={RUNNING.has(s)} /> : null}

      {task.quality && "delivery" in task.quality ? (
        <Verification key={task.id} taskId={isXbox ? undefined : task.id} q={task.quality as TaskQuality} running={RUNNING.has(s)} shotSrc={shotSrc} onZoom={onZoom} />
      ) : null}

      {tests.length ? (
        <section className="n-panel ws-card">
          <div className="nova-sectiontitle"><h2>Checks</h2><span>{passed} passed{failed ? ` · ${failed} failed` : ""}</span></div>
          <ul className="ws-tests">
            {tests.map((x, i) => {
              const ok = okStatus(x);
              return (
                <li key={i}>
                  <span className={`n-dot ${ok ? "is-ok" : "is-bad"}`} />
                  <code>{x.command}</code>
                  <span className="ws-test-st">{x.status || (ok ? "passed" : "failed")} · exit {x.exit}</span>
                </li>
              );
            })}
          </ul>
        </section>
      ) : null}

      {shots.length ? (
        <section className="n-panel ws-card">
          <div className="nova-sectiontitle"><h2>Screenshots</h2><span><button type="button" className="ws-link" onClick={() => onTab("preview")}>All {shots.length}</button></span></div>
          <div className="ws-shots is-strip">
            {shots.slice(-4).map((name) => (
              <button key={name} type="button" className="ws-shot" onClick={() => onZoom({ url: shotSrc(name), caption: name })}>
                <img src={shotSrc(name)} alt={`Agent screenshot: ${name}`} loading="lazy" />
                <span>{name}</span>
              </button>
            ))}
          </div>
        </section>
      ) : null}

      {showPromptCard ? <section className="n-panel ws-card">
        <div className="nova-sectiontitle">
          <h2>Instructions</h2>
          {String(task.prompt || "").length >= 360 ? (
            <span><button type="button" className="ws-link" onClick={() => setShowPrompt(!showPrompt)}>{showPrompt ? "Collapse" : "Show all"}</button></span>
          ) : null}
        </div>
        <p className={`ws-prompt${showPrompt ? "" : " is-clamped"}`}>{task.prompt}</p>
      </section> : null}

      {latest.length ? (
        <section className="n-panel ws-card">
          <div className="nova-sectiontitle"><h2>Latest activity</h2><span><button type="button" className="ws-link" onClick={() => onTab("activity")}>Open activity</button></span></div>
          <ol className="ws-mini-feed">
            {latest.map((e) => (
              <li key={e.id}><span className={`n-dot ${e.kind === "error" ? "is-bad" : "is-accent"}`} />{eventSummary(e)}<time>{timeAgo(e.ts)}</time></li>
            ))}
          </ol>
        </section>
      ) : null}
    </div>
  );
}

function eventSummary(e: AgentEvent): string {
  const d = (e.data || {}) as Record<string, unknown>;
  const text = String(d.text || d.message || d.title || "");
  if (text) return text.length > 140 ? `${text.slice(0, 138)}…` : text;
  if (d.tool) return `Used ${String(d.tool)}`;
  return String(e.kind || "event");
}

const Q_TONE: Record<string, string> = { passed: "ok", verified: "ok", evidenced: "ok", failed: "bad", missing: "bad", unavailable: "warn", unverified: "warn", warning: "warn", skipped: "muted", pending: "muted" };
const Q_DELIVERY: Record<string, string> = {
  verified: "Verified by NOVA",
  failed: "Verification failed",
  unverified: "Not verified",
  pending: "Not verified yet",
};

/** Compact verification summary. The agent's claim (Result card) and the owner's acceptance (the request) stay separate. */
/** One quiet line: how NOVA set up the run (deterministic classification, no model call). */
export function WorkflowCard({ w }: { w: TaskWorkflow }) {
  const kind = [w.title, w.visual ? (w.scope === "full" ? "full design workflow" : "design rules") : "", w.large ? "large" : ""].filter(Boolean).join(" · ");
  return (
    <section className="n-panel ws-card" data-testid="task-workflow">
      <div className="nova-sectiontitle"><h2>How NOVA set up this task</h2><span className="n-chip">{kind}</span></div>
      <p className="ws-verify-note">Steps: {w.stages.join(" → ")}</p>
      <p className="ws-verify-note">{w.skills.length ? `Skills given to the agent: ${w.skills.join(", ")}` : "No extra skills were needed."}</p>
    </section>
  );
}

export function Verification({ q, taskId, running, shotSrc, onZoom }: { q: TaskQuality; taskId?: number; running: boolean; shotSrc: (n: string) => string; onZoom: (z: { url: string; caption: string }) => void }) {
  const [profile, setProfile] = useState<TaskQuality["verification_profile"]>();
  const [savingProfile, setSavingProfile] = useState(false);
  const [profileError, setProfileError] = useState("");
  const selectProfile = async (choice: "auto" | "game") => {
    if (taskId === undefined) return;
    setSavingProfile(true);
    setProfileError("");
    try {
      const saved = await api.setVerificationProfile(taskId, choice);
      setProfile(saved.verification_profile);
    } catch (e) {
      setProfileError(e instanceof Error ? e.message : "Could not save verification profile.");
    } finally {
      setSavingProfile(false);
    }
  };
  const failed = q.checks.filter((c) => ["failed", "missing"].includes(c.status));
  const passed = q.checks.filter((c) => c.status === "passed").length;
  const met = q.criteria.filter((c) => ["verified", "evidenced"].includes(c.status)).length;
  const delivery = running ? "pending" : q.delivery;
  const tone = Q_TONE[delivery] || "muted";
  const money = (n: number) => `$${n.toFixed(2)}`;
  return (
    <section className={`n-panel ws-card ws-verify is-${tone}`} data-testid="task-verification">
      <div className="nova-sectiontitle">
        <h2>Verification</h2>
        <span className="n-chip"><span className={`n-dot is-${tone}`} />{running ? "Running…" : Q_DELIVERY[delivery] || delivery}</span>
      </div>
      <p className="ws-verify-note">
        {q.enabled
          ? "NOVA checks the result itself (tests, a real browser, screenshots) before it can count as done. Accepting it stays your decision."
          : "Verification is turned off (Settings → Agent tools)."}
      </p>
      {q.enabled && taskId !== undefined && q.verification_profile !== undefined ? (
        <label className="ws-verify-note">
          Browser checks for the next run{" "}
          <select className="n-control" value={profile ?? q.verification_profile}
            disabled={running || savingProfile}
            onChange={(e) => void selectProfile(e.target.value === "game" ? "game" : "auto")}>
            <option value="auto">Automatic</option>
            <option value="game">Browser game</option>
          </select>
        </label>
      ) : null}
      {profileError ? <p role="alert" className="ws-verify-note">{profileError}</p> : null}
      <p className="ws-verify-note">
        {q.run ? `Run ${q.run} · ` : ""}{q.seconds ? `${Math.round(q.seconds)} s · ` : ""}automatic corrections {q.attempts}/{q.limit} · cost {money(q.cost_usd)}{q.budget_usd ? ` of ${money(q.budget_usd)}` : ""}
      </p>
      {q.blockers.length ? (
        <div className="ws-notdone"><Warning size={16} /><div><b>Blocked</b><p>{q.blockers.join("; ")}</p></div></div>
      ) : null}
      {q.checks.length ? (
        <ul className="ws-tests" aria-label="Checks run by NOVA">
          {q.checks.map((c) => (
            <li key={c.id}>
              <span className={`n-dot is-${Q_TONE[c.status] || "muted"}`} />
              <span>{c.label}</span>
              <span className="ws-test-st">{c.status}{c.detail ? ` · ${c.detail}` : ""}</span>
            </li>
          ))}
        </ul>
      ) : null}
      <details className="ws-details" open={failed.length > 0 || q.criteria.some((c) => ["missing", "failed"].includes(c.status))}>
        <summary>Acceptance criteria · {met}/{q.criteria.length} met{passed ? ` · ${passed} checks passed` : ""}</summary>
        <ul className="ws-tests">
          {q.criteria.map((c) => (
            <li key={c.id}>
              <span className={`n-dot is-${Q_TONE[c.status] || "muted"}`} />
              <span><b>{c.id}</b> {c.text}{c.level !== "mandatory" ? ` (${c.level})` : ""}</span>
              <span className="ws-test-st">{c.status}{c.why ? ` · ${c.why}` : ""}</span>
            </li>
          ))}
        </ul>
      </details>
      {q.shots?.length ? (
        <div className="ws-shots is-strip">
          {q.shots.map((name) => (
            <button key={name} type="button" className="ws-shot" onClick={() => onZoom({ url: shotSrc(name), caption: `NOVA verification: ${name}` })}>
              <img src={shotSrc(name)} alt={`NOVA verification screenshot: ${name}`} loading="lazy" />
              <span>{name}</span>
            </button>
          ))}
        </div>
      ) : null}
      {q.history.length > 1 ? (
        <p className="ws-verify-note">History: {q.history.map((h) => `run ${h.run} ${h.delivery}`).join(" → ")}</p>
      ) : null}
    </section>
  );
}

/** Rows rendered at once; "Show earlier" adds more. Thousands of rows with long outputs crashed phone browsers. */
const FEED_PAGE = 120;

export function ActivityFeed({ events, running, earlier = false, onLoadEarlier, loadingEarlier = false }: {
  events: AgentEvent[];
  running: boolean;
  earlier?: boolean;
  onLoadEarlier?: () => void | Promise<void>;
  loadingEarlier?: boolean;
}) {
  const feedRef = useRef<HTMLOListElement>(null);
  const [following, setFollowing] = useState(true);
  const [details, setDetails] = useState(true);
  // While following, only the newest FEED_PAGE rows are rendered. When the reader scrolls up, the window is anchored at
  // its first row, so new events never shift what they are reading; "Show earlier" moves the anchor back.
  const [anchor, setAnchor] = useState<number | null>(null);
  const reveal = useRef(false);
  const visible = anchor !== null ? events.filter((e) => Number(e.id) >= anchor) : events.slice(Math.max(0, events.length - FEED_PAGE));
  const hidden = events.length - visible.length;
  const firstId = events[0]?.id;
  useEffect(() => {
    // Older events were just loaded on request: show them.
    if (reveal.current && firstId !== undefined) {
      reveal.current = false;
      setAnchor(Number(firstId));
    }
  }, [firstId]);
  useEffect(() => {
    const feed = feedRef.current;
    if (feed && following) feed.scrollTop = feed.scrollHeight;
  }, [events[events.length - 1]?.id, following]);
  const onScroll = () => {
    const feed = feedRef.current;
    if (!feed) return;
    const atBottom = feed.scrollHeight - feed.scrollTop - feed.clientHeight < 48;
    setFollowing((cur) => (cur === atBottom ? cur : atBottom));
    if (!atBottom && anchor === null && visible.length) setAnchor(Number(visible[0].id));
    else if (atBottom && anchor !== null && visible.length > FEED_PAGE) setAnchor(null);
  };
  const showEarlier = () => {
    setFollowing(false);
    const idx = events.findIndex((e) => Number(e.id) >= Number(visible[0]?.id ?? 0));
    if (idx >= FEED_PAGE) setAnchor(Number(events[idx - FEED_PAGE].id));
    else {
      if (events.length) setAnchor(Number(events[0].id));
      if (earlier && onLoadEarlier) {
        reveal.current = true;
        void onLoadEarlier();
      }
    }
  };
  const jumpToLatest = () => {
    setAnchor(null);
    setFollowing(true);
  };
  return (
    <section className="n-panel ws-card ws-activity">
      <div className="nova-sectiontitle">
        <h2>{running ? "Live activity" : "Activity"}</h2>
        <span className="ws-activity-tools">
          <button type="button" className="ws-link" aria-pressed={details} onClick={() => setDetails(!details)}>{details ? "Hide" : "Show"} tool details</button>
        </span>
      </div>
      <ol className={`nova-events ws-feed${details ? "" : " is-compact"}`} ref={feedRef} onScroll={onScroll} data-testid="agent-feed">
        {hidden > 0 || earlier ? (
          <li className="ws-earlier">
            <button type="button" className="n-btn is-sm is-ghost" disabled={loadingEarlier} onClick={showEarlier} data-testid="feed-earlier">
              {loadingEarlier ? "Loading…" : `Show earlier steps${hidden > 0 ? ` (${hidden} more loaded)` : ""}`}
            </button>
          </li>
        ) : null}
        {visible.map((e) => <EventRow key={e.id} event={e} details={details} />)}
        {events.length === 0 ? <li className="n-empty-line">{running ? "Waiting for the first event…" : "No events recorded."}</li> : null}
      </ol>
      {!following && events.length ? (
        <button type="button" className="n-btn is-sm ws-jump" onClick={jumpToLatest}>Jump to latest</button>
      ) : null}
    </section>
  );
}

/** Long text is cut to a preview; the rest is rendered only when asked for. */
function Clamp({ text, max, pre = false }: { text: string; max: number; pre?: boolean }) {
  const [open, setOpen] = useState(false);
  const long = text.length > max;
  const body = long && !open ? `${text.slice(0, max)}…` : text;
  return (
    <>
      {pre ? <pre className="nova-pre ws-tool">{body}</pre> : <div className="ws-event-text">{body}</div>}
      {long ? <button type="button" className="ws-link ws-more" onClick={() => setOpen(!open)}>{open ? "Show less" : `Show all (${Math.round(text.length / 1000)}k characters)`}</button> : null}
    </>
  );
}

const EventRow = memo(function EventRow({ event, details }: { event: AgentEvent; details: boolean }) {
  const data = (event.data || {}) as Record<string, unknown>;
  const kind = String(event.kind || event.type || "event");
  const text = String(data.text || data.message || data.title || "");
  const tool = data.tool ? String(data.tool) : "";
  const command = (data.input as Record<string, unknown> | undefined)?.command;
  const exit = data.exit;
  const status = data.status ? String(data.status) : "";
  return (
    <li className={`nova-event ws-event is-${kind}`}>
      <div className="ws-event-head">
        <span className={`ws-kind is-${kind}`}>{kind === "tool" && tool ? tool : kind}</span>
        {status ? <span className="ws-event-st">{status}</span> : null}
        {exit !== undefined && exit !== null ? <span className={`ws-event-st${Number(exit) ? " is-bad" : ""}`}>exit {String(exit)}</span> : null}
        <time>{dateTime(event.ts)}</time>
      </div>
      {text ? <Clamp text={text} max={kind === "thinking" ? 400 : 1200} /> : null}
      {details && command ? <Clamp text={String(command)} max={600} pre /> : null}
      {details && data.output ? <Clamp text={String(data.output)} max={1200} pre /> : null}
    </li>
  );
});

export function Changes({ id, files }: { id: number; files: Array<{ path: string; status: string; added: number; removed: number }> }) {
  const [diff, setDiff] = useState<{ stat?: string; diff?: string } | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let alive = true;
    api
      .taskDiff(id)
      .then((d) => alive && setDiff(d as { stat?: string; diff?: string }))
      .catch((e) => alive && setError(errorMessage(e)));
    return () => {
      alive = false;
    };
  }, [id]);
  // Split the unified diff per file so each file can be reviewed on its own.
  const perFile = useMemo(() => {
    const map = new Map<string, string>();
    const text = diff?.diff || "";
    const parts = text.split(/^(?=diff --git )/m);
    for (const part of parts) {
      const m = part.match(/^diff --git a\/(.+?) b\//);
      if (m) map.set(m[1], part);
    }
    return map;
  }, [diff]);
  const rows = files.length ? files : [...perFile.keys()].map((path) => ({ path, status: "changed", added: 0, removed: 0 }));
  const added = files.reduce((n, f) => n + (f.added || 0), 0);
  const removed = files.reduce((n, f) => n + (f.removed || 0), 0);
  return (
    <section className="n-panel ws-card">
      <div className="nova-sectiontitle">
        <h2>{rows.length} changed file{rows.length === 1 ? "" : "s"}</h2>
        {files.length ? <span><b className="ws-add">+{added}</b> <b className="ws-del">−{removed}</b></span> : null}
      </div>
      {error ? <p className="n-empty-line">The diff could not be loaded: {error}</p> : null}
      {!diff && !error ? <Loading label="Loading changes" /> : null}
      {diff && !rows.length ? <p className="n-empty-line">No textual changes recorded.</p> : null}
      <ul className="ws-files">
        {rows.map((f) => (
          <li key={f.path}>
            <details>
              <summary>
                <Document size={16} />
                <code>{f.path}</code>
                <span className="ws-file-st">{f.status}</span>
                {f.added || f.removed ? <span className="ws-file-n"><b className="ws-add">+{f.added}</b> <b className="ws-del">−{f.removed}</b></span> : null}
              </summary>
              <DiffBlock text={perFile.get(f.path) || ""} />
            </details>
          </li>
        ))}
      </ul>
    </section>
  );
}

function DiffBlock({ text }: { text: string }) {
  if (!text) return <p className="n-empty-line">No diff text for this file.</p>;
  const lines = text.split("\n").slice(0, 1200);
  return (
    <pre className="ws-diff n-quiet">
      {lines.map((line, i) => (
        <span key={i} className={line.startsWith("+") && !line.startsWith("+++") ? "is-add" : line.startsWith("-") && !line.startsWith("---") ? "is-del" : line.startsWith("@@") ? "is-hunk" : undefined}>
          {line}
          {"\n"}
        </span>
      ))}
    </pre>
  );
}

/** The runner reports "static" (files served from the project) or "command" (a server from .vellur/preview.json); both are
 * web pages. "web" is accepted for older runners. */
export const WEB_PREVIEW = new Set(["static", "command", "web"]);

export function PreviewPane({ id, modified, shots, shotSrc, onZoom }: { id: number; modified?: number | null; shots: string[]; shotSrc: (n: string) => string; onZoom: (z: { url: string; caption: string }) => void }) {
  const [preview, setPreview] = useState<PreviewInfo | null>(null);
  const [, tick] = useState(0);
  useEffect(() => {
    const timer = window.setInterval(() => tick((n) => n + 1), 10000);
    return () => window.clearInterval(timer);
  }, []);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [key, setKey] = useState(0);
  const [device, setDevice] = useState<"desktop" | "tablet" | "phone">("desktop");
  const load = async (fresh = false) => {
    setLoading(true);
    setError("");
    try {
      setPreview(await api.taskPreview(id));
      if (fresh) setKey((k) => k + 1);
    } catch (reason) {
      setPreview(null);
      setError(errorMessage(reason));
    } finally {
      setLoading(false);
    }
  };
  // Opening the Preview tab shows the page at once, as the live preview always did.
  useEffect(() => {
    setPreview(null);
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);
  const web = Boolean(preview && WEB_PREVIEW.has(String(preview.mode)) && preview.url);
  const previewUrl = preview?.url
    ? (String(preview.url).startsWith("/autopilot/") ? String(preview.url).slice("/autopilot/".length) : String(preview.url))
    : "";
  const changedAt = Math.max(modified || 0, preview?.modified || 0);
  const root = String(preview?.root || "");
  const command = String(preview?.command || "");
  const log = String(preview?.log || "").trim();
  const source = preview?.mode === "command" && command ? `Started with: ${command}`
    : preview?.mode === "static" ? `Serving ${root && root !== "." ? `${root}/` : "the project folder"}` : "";
  const width = device === "phone" ? 390 : device === "tablet" ? 820 : undefined;
  return (
    <>
      <section className="n-panel ws-card" data-testid="preview-pane">
        <div className="nova-sectiontitle">
          <h2>Live preview</h2>
          {web ? <span><a href={previewUrl} target="_blank" rel="noreferrer">Open in new tab ↗</a></span> : null}
        </div>
        <div className="ws-preview-bar">
          <button type="button" className="n-btn is-sm" disabled={loading} onClick={() => void load(true)}>
            {preview ? <Renew size={16} /> : <Play size={16} />} {loading ? "Checking…" : preview ? "Reload preview" : "Start preview"}
          </button>
          {web ? (
            <div className="n-seg" role="group" aria-label="Preview size">
              <button type="button" aria-pressed={device === "desktop"} onClick={() => setDevice("desktop")} aria-label="Desktop"><Laptop size={16} /></button>
              <button type="button" aria-pressed={device === "tablet"} onClick={() => setDevice("tablet")} aria-label="Tablet"><Tablet size={16} /></button>
              <button type="button" aria-pressed={device === "phone"} onClick={() => setDevice("phone")} aria-label="Phone"><Mobile size={16} /></button>
            </div>
          ) : null}
          {web && source ? <span className="ws-preview-src" title={source}>{source}</span> : null}
          {web ? <span className="ws-preview-src" data-testid="preview-modified" title="Last file change in the preview source or exported build; Reload loads the latest version.">
            {changedAt ? `Content modified ${timeAgo(changedAt)}` : "Content change time unavailable"}
            {modified && preview?.modified && modified > preview.modified ? " · changed since opening; reload for latest" : ""}
          </span> : null}
        </div>
        {error ? <InlineNotification kind="error" lowContrast title="Preview could not start" subtitle={error} hideCloseButton /> : null}
        {web ? (
          <div className="ws-frame-wrap">
            <iframe key={`w${key}`} className="nova-preview-frame ws-frame" style={width ? { maxInlineSize: `${width}px` } : undefined} src={previewUrl} title="Task preview" sandbox="allow-scripts allow-forms allow-popups allow-modals allow-pointer-lock" />
          </div>
        ) : null}
        {web && preview?.mode === "command" ? (
          <p className="ws-note">The first start of a preview server can take a few seconds. If the page shows an error, press Reload preview{log ? " or read the server log below" : ""}.</p>
        ) : null}
        {web && preview?.mode === "command" && log ? (
          <details className="ws-preview-log"><summary>Preview server log</summary><pre>{log}</pre></details>
        ) : null}
        {preview?.mode === "model" ? (
          <iframe key={`m${key}`} className="nova-preview-frame nova-preview-3d ws-frame" src={`3d/?task=${id}&embed=1`} title="3D Studio preview" sandbox="allow-scripts allow-same-origin allow-downloads allow-popups allow-modals" />
        ) : null}
        {preview?.mode === "none" ? <p className="n-empty-line">There is no web page to show ({preview.why || "nothing found"}). Ask the agent for a page or a preview HTML file.</p> : null}
        {preview && !web && !["model", "none"].includes(String(preview.mode)) ? (
          <p className="n-empty-line">This preview type ({String(preview.mode || "unknown")}) cannot be shown here{preview.why ? `: ${preview.why}` : ""}.</p>
        ) : null}
        {!preview && !error && loading ? <Loading label="Starting the preview" /> : null}
      </section>
      <section className="n-panel ws-card">
        <div className="nova-sectiontitle"><h2>Screenshots</h2><span>{shots.length} taken by the agent</span></div>
        {shots.length ? (
          <div className="ws-shots">
            {shots.map((name) => (
              <button key={name} type="button" className="ws-shot" onClick={() => onZoom({ url: shotSrc(name), caption: name })}>
                <img src={shotSrc(name)} alt={`Agent screenshot: ${name}`} loading="lazy" />
                <span>{name}</span>
              </button>
            ))}
          </div>
        ) : (
          <p className="n-empty-line">No screenshots yet. Ask the agent to take desktop and mobile screenshots.</p>
        )}
      </section>
    </>
  );
}

export function DeliveryPane({
  task,
  delivery,
  onChanged,
  onReview,
}: {
  task: AgentTask;
  delivery: { data: import("../api/types").Delivery | null; loading: boolean; error: string; reload: () => void };
  onChanged: () => void;
  onReview: () => void;
}) {
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const publish = async (direct: boolean) => {
    if (busy) return;
    const where = direct ? `directly to ${task.base || "the base branch"}` : "as a new draft pull request";
    if (!window.confirm(`Publish ${task.files_changed ?? "the"} changed files ${where}?\n\nThis never installs anything on the server.`)) return;
    setBusy(direct ? "push" : "pr");
    setError("");
    try {
      await (direct ? api.pushTask(task.id) : api.publishTask(task.id));
      onChanged();
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy("");
    }
  };
  return (
    <>
      <section className="n-panel ws-card ws-publish" aria-label="Publish to GitHub">
        <div className="nova-sectiontitle"><h2>Publish</h2><span>{task.can_publish ? `${task.files_changed ?? 0} changed files` : task.publish_why || "not available"}</span></div>
        <p className="ws-note">A pull request is a proposal on GitHub. It changes nothing on the server until it is merged and you approve that exact version in Release.</p>
        <div className="ws-quick">
          <button type="button" className="n-btn is-primary" disabled={!task.can_publish || !!busy} onClick={() => void publish(false)}>
            {busy === "pr" ? "Creating pull request…" : task.pr_url ? "Retry pull request" : "Create pull request"}
          </button>
          <button type="button" className="n-btn" disabled={!task.can_publish || !!busy} onClick={() => void publish(true)}>
            {busy === "push" ? "Pushing…" : `Push to ${task.base || "base branch"}`}
          </button>
          {task.pr_url ? <a className="n-btn is-ghost" href={task.pr_url} target="_blank" rel="noreferrer">Open pull request ↗</a> : null}
        </div>
        {!task.can_publish && task.publish_why ? <p className="n-empty-line">Unavailable: {task.publish_why}.</p> : null}
        {error ? <InlineNotification kind="error" lowContrast title="GitHub" subtitle={error} hideCloseButton /> : null}
      </section>
      <section className="n-panel ws-card" aria-label="Release status">
        <div className="nova-sectiontitle"><h2>Release status</h2><span>{delivery.data?.checked_at ? `Checked ${timeAgo(delivery.data.checked_at)}` : ""}</span></div>
        {delivery.loading && !delivery.data ? <Loading label="Reading delivery" /> : null}
        {delivery.error ? <InlineNotification kind="error" lowContrast title="Delivery unavailable" subtitle={delivery.error} hideCloseButton /> : null}
        {delivery.data?.stages ? <DeliveryCard task={task} data={delivery.data} onReview={onReview} onRecheck={() => delivery.reload()} /> : null}
        {!delivery.data && !delivery.loading && !delivery.error ? <p className="n-empty-line">Delivery stages are unknown until the installer reports them.</p> : null}
      </section>
    </>
  );
}

export function Inspector({ task, running, onChanged }: { task: AgentTask; running: boolean; onChanged: () => void }) {
  const [stopping, setStopping] = useState(false);
  const stop = async () => {
    if (stopping || !window.confirm("Stop this agent task?")) return;
    setStopping(true);
    try {
      await api.cancelTask(task.id);
      onChanged();
    } catch (reason) {
      window.alert(errorMessage(reason));
    } finally {
      setStopping(false);
    }
  };
  const rows: Array<[string, ReactNode]> = [
    ["Process", running ? "running" : String(task.state || "unknown")],
    ["Outcome", task.outcome || "not judged"],
    ["Cost", money(task.cost_usd)],
    ["Runs", String(task.runs ?? 1)],
    ["Changed files", String(task.files_changed ?? 0)],
    ["Repository", task.repo || "empty workspace"],
    ["Branch", String(task.branch || task.base || "default")],
    ["Model route", task.model || "—"],
    ["Effective model", task.effective_model || "—"],
    ["Started", task.started ? dateTime(task.started as number) : "—"],
    ["Ended", task.ended ? dateTime(task.ended as number) : running ? "still running" : "—"],
  ];
  return (
    <section className="n-panel ws-card ws-inspector" aria-label="Task facts">
      <div className="nova-sectiontitle"><h2>Details</h2></div>
      <dl className="ws-facts">
        {rows.map(([k, v]) => (
          <div key={k}><dt>{k}</dt><dd>{v}</dd></div>
        ))}
      </dl>
      {task.pr_url ? <a className="n-btn is-sm ws-wide" href={task.pr_url} target="_blank" rel="noreferrer">Open pull request ↗</a> : null}
      {running ? (
        <button type="button" className="n-btn is-danger is-sm ws-wide" disabled={stopping} onClick={() => void stop()}>
          <StopFilled size={16} /> {stopping ? "Stopping…" : "Stop task"}
        </button>
      ) : null}
    </section>
  );
}

export function FollowUp({ task, running, onSent }: { task: AgentTask; running: boolean; onSent: () => void }) {
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const att = useAttachments();
  if (!running && !task.can_message) return null;
  const send = async () => {
    if (!text.trim() || sending) return;
    setSending(true);
    setError("");
    try {
      await api.sendTaskMessage(task.id, text.trim(), att.items.map((x) => x.id));
      setText("");
      att.setItems([]);
      onSent();
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setSending(false);
    }
  };
  return (
    <div className="ws-follow n-panel">
      {error ? <InlineNotification kind="error" lowContrast title="Message failed" subtitle={error} hideCloseButton /> : null}
      {att.error ? <InlineNotification kind="error" lowContrast title="Upload failed" subtitle={att.error} hideCloseButton /> : null}
      {att.chips}
      <div className="ws-follow-row">
        {att.input}
        <button type="button" className="n-btn is-ghost is-icon" disabled={att.uploading} onClick={att.open} aria-label="Attach files">
          <AttachmentIcon size={18} />
        </button>
        <textarea
          id="task-follow"
          aria-label="Follow up"
          rows={1}
          placeholder={running ? "Add a constraint or ask for a change…" : "Continue this task, e.g. “also add tests”…"}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) void send();
          }}
        />
        <button type="button" className="n-btn is-primary is-icon" disabled={sending || !text.trim()} onClick={() => void send()} aria-label="Send">
          <Send size={18} />
        </button>
      </div>
      {!running ? <p className="ws-note">Continues in the same agent session and starts a new run.</p> : null}
    </div>
  );
}
