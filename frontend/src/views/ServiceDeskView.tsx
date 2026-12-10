import { useEffect, useMemo, useState, type ReactNode } from "react";
import { InlineNotification } from "@carbon/react";
import {
  Add,
  ArrowLeft,
  ArrowRight,
  Attachment as AttachmentIcon,
  Chat,
  Checkmark,
  Close,
  Help,
  Launch,
  Renew,
  Send,
  StopFilled,
  Undo,
} from "@carbon/icons-react";
import { api } from "../api/client";
import type { Ticket, TicketDetail, TicketEvent } from "../api/types";
import { EvidencePane } from "../components/Evidence";
import { Lightbox } from "../components/Lightbox";
import { LoadError, Loading } from "../components/Ui";
import { useAsync } from "../hooks";
import { RUNNING_STATES, useLive } from "../live";
import { navigate, type Route } from "../router";
import { NowStatus } from "./agent/NowStatus";
import { dateTime, errorMessage, money, timeAgo } from "../utils";
import {
  ActivityFeed,
  Changes,
  DeliveryPane,
  Lifecycle,
  MODEL_ROLES,
  NewRequest,
  Overview,
  PreviewPane,
  useAttachments,
  useTaskData,
} from "./AgentView";

export const STATUS_LABEL: Record<string, string> = {
  new: "New",
  queued: "Queued",
  in_progress: "In progress",
  waiting_input: "Waiting for you",
  ready_for_review: "Ready for review",
  revision_requested: "Revision requested",
  resolved: "Resolved",
  closed: "Closed",
  cancelled: "Cancelled",
};
const STATUS_TONE: Record<string, string> = {
  new: "accent", queued: "ok", in_progress: "ok", revision_requested: "ok", waiting_input: "bad",
  ready_for_review: "warn", resolved: "accent", closed: "muted", cancelled: "muted",
};
const WORKING = new Set(["queued", "in_progress", "revision_requested"]);

export function StatusPill({ status }: { status: string }) {
  return (
    <span className={`n-chip tk-status is-${STATUS_TONE[status] || "muted"}`}>
      <span className={`n-dot is-${STATUS_TONE[status] || "muted"}${WORKING.has(status) ? " is-live" : ""}`} />
      {STATUS_LABEL[status] || status}
    </span>
  );
}

export function ServiceDeskView({ route }: { route: Route }) {
  if (route.param === "new") return <NewRequest />;
  if (route.param) return <TicketWorkspace id={Number(route.param)} />;
  return <DeskList />;
}

/* ── Service Desk list ───────────────────────────────────────────────────────────────────── */
type View = "mine" | "active" | "resolved" | "closed" | "all";
const VIEWS: Array<[View, string, (t: Ticket) => boolean]> = [
  ["mine", "Needs me", (t) => t.status === "ready_for_review" || t.status === "waiting_input"],
  ["active", "Active", (t) => ["new", "queued", "in_progress", "revision_requested"].includes(t.status)],
  ["resolved", "Resolved", (t) => t.status === "resolved"],
  ["closed", "Closed", (t) => t.status === "closed" || t.status === "cancelled"],
  ["all", "All", () => true],
];

function DeskList() {
  const live = useLive();
  const list = useAsync(() => api.tickets(), []);
  const data = list.data ?? live.tickets;
  const tickets = data?.tickets ?? [];
  const [view, setView] = useState<View>(() => (tickets.some(VIEWS[0][2]) ? "mine" : "all"));
  const [q, setQ] = useState("");
  const [type, setType] = useState("");
  const [project, setProject] = useState("");
  const projects = useMemo(() => [...new Set(tickets.map((t) => t.project || t.repo).filter(Boolean))], [tickets]);
  const pred = VIEWS.find((v) => v[0] === view)![2];
  const shown = tickets.filter((t) => {
    if (!pred(t)) return false;
    if (type && t.type !== type) return false;
    if (project && (t.project || t.repo) !== project) return false;
    const needle = q.trim().toLowerCase();
    return !needle || `${t.number} ${t.title} ${t.description} ${t.repo}`.toLowerCase().includes(needle);
  });
  const needsMe = tickets.filter(VIEWS[0][2]).length;
  const activeCount = tickets.filter(VIEWS[1][2]).length;
  const resolvedCount = tickets.filter(VIEWS[2][2]).length;
  const spend = tickets.reduce((sum, t) => sum + (t.cost_usd || 0), 0);
  const hour = new Date().getHours();
  const greeting = hour < 5 ? "Working late" : hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
  const runningCount = tickets.filter((t) => ["new", "queued", "in_progress", "revision_requested"].includes(t.status)).length;

  return (
    <div className="nova-view">
      <header className="ag-head">
        <div>
          <span className="n-eyebrow"><span className="mc-rule" />Home · Service Desk</span>
          <h1 className="n-title">Requests</h1>
          <p className="n-sub">Every objective you give NOVA lives here with its revisions, results and delivery.</p>
        </div>
        <button type="button" className="n-btn is-primary" onClick={() => navigate("desk/new")}>
          <Add size={16} /> New request
        </button>
      </header>
      <section className="desk-home" aria-label="Overview">
        <div className="desk-hero">
          <span className="n-eyebrow">The studio is {needsMe ? "waiting on you" : runningCount ? "in flight" : "ready"}</span>
          <h2>{greeting}. {needsMe ? `${needsMe} ${needsMe === 1 ? "request needs" : "requests need"} your review.` : "Nothing needs you right now."}</h2>
          <p>
            {runningCount
              ? `${runningCount} ${runningCount === 1 ? "execution is" : "executions are"} moving. You can keep working; NOVA will leave the result and the evidence here.`
              : "Give NOVA one clear objective and it will plan, build and verify the result before asking for your approval."}
          </p>
          <div className="desk-hero-actions">
            <button type="button" className="n-btn is-primary" onClick={() => navigate("desk/new")}>
              <Add size={16} /> Start a request
            </button>
            <button type="button" className="n-btn" onClick={() => navigate("chat")}>
              <Chat size={16} /> Talk it through
            </button>
          </div>
        </div>
        <div className="desk-kpis">
          <button type="button" className="desk-kpi is-needs" onClick={() => setView("mine")} aria-label={`Show ${needsMe} requests that need you`}>
            <span className="n-eyebrow">Needs you</span>
            <strong>{needsMe}</strong>
            <small>{needsMe ? "Review or answer" : "All clear"}</small>
          </button>
          <button type="button" className="desk-kpi" onClick={() => setView("active")} aria-label={`Show ${activeCount} active requests`}>
            <span className="n-eyebrow">Active</span>
            <strong>{activeCount}</strong>
            <small>{runningCount ? `${runningCount} running` : "None running"}</small>
          </button>
          <button type="button" className="desk-kpi" onClick={() => setView("resolved")} aria-label={`Show ${resolvedCount} resolved requests`}>
            <span className="n-eyebrow">Resolved</span>
            <strong>{resolvedCount}</strong>
            <small>Ready to close</small>
          </button>
          <button type="button" className="desk-kpi" onClick={() => navigate("wallet")} aria-label="Open wallet and usage">
            <span className="n-eyebrow">Spend</span>
            <strong>{money(spend)}</strong>
            <small>Lifetime, all requests</small>
          </button>
        </div>
      </section>
      <div className="ag-toolbar">
        <div className="n-seg" role="tablist" aria-label="Request views">
          {VIEWS.map(([id, label, p]) => (
            <button key={id} type="button" role="tab" aria-selected={view === id} onClick={() => setView(id)}>
              {label} · {tickets.filter(p).length}
            </button>
          ))}
        </div>
        <div className="tk-filters">
          <select className="n-field tk-filter" aria-label="Request type" value={type} onChange={(e) => setType(e.target.value)}>
            <option value="">All types</option>
            {Object.entries(data?.types ?? {}).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
          {projects.length > 1 ? (
            <select className="n-field tk-filter" aria-label="Project" value={project} onChange={(e) => setProject(e.target.value)}>
              <option value="">All projects</option>
              {projects.map((p) => <option key={p} value={p}>{p}</option>)}
            </select>
          ) : null}
          <input className="n-field ag-search" placeholder="Search requests" aria-label="Search requests" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
      </div>
      {list.error ? <LoadError message={list.error} onRetry={list.reload} /> : null}
      {list.loading && !data ? <Loading label="Loading requests" /> : null}
      <section className="n-panel tk-table" aria-label="Requests">
        <div className="tk-thead" aria-hidden="true">
          <span>Request</span><span>Status</span><span>Project</span><span>Updated</span><span>Cost</span>
        </div>
        {!list.loading && shown.length === 0 ? (
          <p className="n-empty-line">{tickets.length ? "Nothing in this view." : "No requests yet. Tell NOVA what you need."}</p>
        ) : null}
        <ul className="n-list">
          {shown.map((t) => (
            <li key={t.id}>
              <a className="tk-row" href={`#/desk/${t.id}`}>
                <span className="tk-main">
                  <small className="tk-num">{t.number} · {t.type_label}</small>
                  <strong>{t.title}</strong>
                  {t.owner_action ? <small className="tk-action">{t.owner_action}</small> : null}
                </span>
                <span className="tk-cell"><StatusPill status={t.status} /></span>
                <span className="tk-cell tk-dim">{t.project || t.repo || "—"}</span>
                <span className="tk-cell tk-dim">{timeAgo(t.updated)}</span>
                <span className="tk-cell tk-dim">{money(t.cost_usd)}</span>
                <ArrowRight size={16} className="tk-go" />
              </a>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

/* ── Ticket workspace ────────────────────────────────────────────────────────────────────── */
type TTab = "overview" | "timeline" | "activity" | "evidence" | "changes" | "preview" | "delivery" | "costs";

function TicketWorkspace({ id }: { id: number }) {
  const live = useLive();
  const tk = useAsync(() => api.ticket(id), [id]);
  const t = tk.data;
  const [execId, setExecId] = useState<number | null>(null);
  const current = execId ?? t?.task_id ?? null;
  const data = useTaskData(current);
  const [tab, setTab] = useState<TTab | null>(null);
  const [composer, setComposer] = useState<"" | "revise" | "question" | "comment">("");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [zoom, setZoom] = useState<{ url: string; caption: string } | null>(null);

  useEffect(() => {
    setExecId(null);
    setTab(null);
  }, [id]);
  useEffect(() => {
    if (tab === null && t) setTab(WORKING.has(t.status) ? "activity" : "overview");
  }, [tab, t]);
  // While the agent works, refresh the request every few seconds so the status follows the execution.
  const execState = String(data.task.data?.state || "");
  useEffect(() => {
    if (!t || !(WORKING.has(t.status) || RUNNING_STATES.has(execState))) return;
    // Paused while the page is hidden (phones keep background tabs alive); refreshed as soon as it is shown again.
    const onVisible = () => { if (!document.hidden) tk.reload(); };
    const timer = window.setTimeout(() => { if (!document.hidden) tk.reload(); else document.addEventListener("visibilitychange", onVisible); }, 4000);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [t, execState]);

  if (tk.loading && !t) return <Loading label="Loading request" />;
  if (tk.error || !t) return <LoadError message={tk.error || "Request not found"} onRetry={tk.reload} />;

  const act = async (name: string, fn: () => Promise<TicketDetail | unknown>, confirm?: string) => {
    if (busy || (confirm && !window.confirm(confirm))) return;
    setBusy(name);
    setError("");
    try {
      await fn();
      tk.reload();
      data.reloadAll();
      live.refresh();
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy("");
    }
  };
  const activeTab: TTab = tab ?? "overview";
  const task = data.task.data;
  const files = data.report?.files ?? [];
  const analysis = t.options?.analysis || (task?.tools?.includes("rea") ? {} : null);
  const tabs: Array<[TTab, string, ReactNode?]> = [
    ["overview", "Overview"],
    ["timeline", "Timeline", t.events.length],
    ["activity", "Activity", data.events.length ? (data.earlier ? `${data.events.length}+` : data.events.length) : undefined],
    ...(analysis ? ([["evidence", "Evidence"]] as Array<[TTab, string]>) : []),
    ["changes", "Changes", task?.files_changed || files.length || undefined],
    ["preview", "Preview", data.shots.length || undefined],
    ["delivery", "Delivery"],
    ["costs", "Costs"],
  ];
  const s = t.status;

  const actions: ReactNode[] = [];
  if (s === "ready_for_review") {
    actions.push(
      <button key="accept" type="button" className="n-btn is-primary" disabled={!!busy} onClick={() => void act("accept", () => api.ticketAction(id, "accept"), "Accept this resolution? Publishing and installation stay separate steps.")}>
        <Checkmark size={16} /> Accept resolution
      </button>,
      <button key="revise" type="button" className="n-btn" onClick={() => setComposer("revise")}><Undo size={16} /> Request revision</button>,
      <button key="ask" type="button" className="n-btn is-ghost" onClick={() => setComposer("question")}><Help size={16} /> Ask a question</button>,
    );
  } else if (s === "waiting_input") {
    actions.push(
      <button key="retry" type="button" className="n-btn is-primary" disabled={!!busy || !t.executions} onClick={() => void act("retry", () => api.ticketAction(id, "retry"))}>
        <Renew size={16} /> {busy === "retry" ? "Starting…" : "Retry"}
      </button>,
      <button key="revise" type="button" className="n-btn" onClick={() => setComposer("revise")}><Send size={16} /> Give instructions</button>,
    );
  } else if (WORKING.has(s)) {
    if (t.task_id && RUNNING_STATES.has(execState)) {
      actions.push(
        <button key="stop" type="button" className="n-btn is-danger" disabled={!!busy} onClick={() => void act("stop", () => api.cancelTask(t.task_id!), "Stop the agent? The request stays open and waits for you.")}>
          <StopFilled size={16} /> Stop the agent
        </button>,
      );
    }
  } else if (s === "resolved") {
    actions.push(
      <button key="close" type="button" className="n-btn is-primary" disabled={!!busy} onClick={() => void act("close", () => api.ticketAction(id, "close"))}><Checkmark size={16} /> Close request</button>,
      <button key="revise" type="button" className="n-btn" onClick={() => setComposer("revise")}><Undo size={16} /> Request revision</button>,
    );
  } else if (s === "closed" || s === "cancelled") {
    actions.push(
      <button key="reopen" type="button" className="n-btn" disabled={!!busy} onClick={() => void act("reopen", () => api.ticketAction(id, "reopen"))}><Renew size={16} /> Reopen</button>,
    );
  }
  const secondary: ReactNode[] = [];
  if (["ready_for_review", "waiting_input"].includes(s)) {
    secondary.push(<button key="close" type="button" className="n-btn is-ghost is-sm" disabled={!!busy} onClick={() => void act("close", () => api.ticketAction(id, "close"), "Close without accepting?")}>Close</button>);
  }
  if (!["resolved", "closed", "cancelled"].includes(s)) {
    secondary.push(<button key="cancel" type="button" className="n-btn is-ghost is-sm" disabled={!!busy} onClick={() => void act("cancel", () => api.ticketAction(id, "cancel"), "Cancel this request? A running agent is stopped.")}>Cancel request</button>);
  }
  secondary.push(<button key="note" type="button" className="n-btn is-ghost is-sm" onClick={() => setComposer("comment")}><Chat size={14} /> Private note</button>);

  return (
    <div className="nova-view ws tk">
      <header className="ws-head">
        <button type="button" className="ag-back" onClick={() => navigate("desk")}><ArrowLeft size={16} /> Service Desk</button>
        <span className="n-eyebrow tk-eyebrow">{t.number} · {t.type_label}{t.revision > 1 ? ` · revision ${t.revision}` : ""}</span>
        <h1 className="ws-title">{t.title}</h1>
        <div className="ws-meta">
          <StatusPill status={s} />
          <span className="n-chip">{t.profile_label}</span>
          <span className="ws-meta-text">
            {t.repo || "empty workspace"} · {task?.effective_model || t.model} · {money(t.cost_usd)}{t.budget_usd ? ` of ${money(t.budget_usd)}` : ""}
          </span>
        </div>
        {task ? <Lifecycle task={task} stages={data.delivery.data?.stages} /> : null}
      </header>

      <div className="tk-bar n-panel" role="toolbar" aria-label="Request actions">
        <div className="tk-bar-main">
          <NowStatus task={task ?? null} events={data.events} live={data.live} starting={WORKING.has(s) && !RUNNING_STATES.has(execState) && execId === null} next={t.owner_action || (WORKING.has(s) ? "" : STATUS_LABEL[s])} />
          <div className="tk-bar-actions">{actions}</div>
        </div>
        <div className="tk-bar-more">{secondary}</div>
      </div>
      {error ? <InlineNotification kind="error" lowContrast title="Action failed" subtitle={error} hideCloseButton /> : null}
      {t.warning ? <InlineNotification kind="warning" lowContrast title="The agent did not start" subtitle={t.warning} hideCloseButton /> : null}
      {composer ? (
        <Composer
          kind={composer}
          ticket={t}
          onClose={() => setComposer("")}
          onDone={() => {
            setComposer("");
            setTab("activity");
            tk.reload();
            data.reloadAll();
            live.refresh();
          }}
        />
      ) : null}

      <div className="ws-grid">
        <div className="ws-main">
          <div className="n-tabs ws-tabs" role="tablist" aria-label="Request sections">
            {tabs.map(([key, label, count]) => (
              <button key={key} type="button" role="tab" aria-selected={activeTab === key} onClick={() => setTab(key)}>
                {label}
                {count ? <span className="n-count">{count}</span> : null}
              </button>
            ))}
          </div>
          {t.runs.length > 1 && ["activity", "evidence", "changes", "preview", "delivery"].includes(activeTab) ? (
            <label className="tk-exec">
              <span>Execution</span>
              <select className="n-field" value={current ?? ""} onChange={(e) => setExecId(Number(e.target.value))}>
                {[...new Map(t.runs.map((r) => [r.task_id, r])).values()].reverse().map((r) => (
                  <option key={r.task_id} value={r.task_id}>#{r.task_id} · revision {r.revision} · {r.state || "?"}</option>
                ))}
              </select>
            </label>
          ) : null}
          {data.eventError ? <InlineNotification kind="warning" lowContrast title="Event stream" subtitle={data.eventError} hideCloseButton /> : null}
          <div className="ws-body" role="tabpanel">
            {activeTab === "overview" ? (
              <>
                <section className="n-panel ws-card">
                  <div className="nova-sectiontitle"><h2>Objective</h2><span>opened {dateTime(t.created)}</span></div>
                  <p className="ws-prompt">{t.description}</p>
                  {analysis?.target ? (
                    <div className="tk-accept"><b>Analysis target</b><p><code>{analysis.target}</code>{analysis.web ? " · isolated browser allowed" : " · static analysis"} · authorized by you</p></div>
                  ) : null}
                  {analysis?.expected ? <div className="tk-accept"><b>Expected output</b><p>{analysis.expected}</p></div> : null}
                  {t.acceptance ? (
                    <div className="tk-accept"><b>Acceptance criteria</b><p>{t.acceptance}</p></div>
                  ) : null}
                  {t.resolution && s !== "waiting_input" ? <div className="tk-accept is-done"><b>Resolution</b><p>{t.resolution}</p></div> : null}
                </section>
                {task ? (
                  <Overview task={task} report={data.report} events={data.events} shots={data.shots} shotSrc={data.shotSrc} onZoom={setZoom} onTab={(x) => setTab(x)} showPrompt={false} />
                ) : (
                  <p className="n-empty-line">No execution yet. Use Retry or Give instructions to start the agent.</p>
                )}
              </>
            ) : null}
            {activeTab === "timeline" ? <Timeline events={t.events} onComment={() => setComposer("comment")} /> : null}
            {activeTab === "activity" ? (current ? <ActivityFeed events={data.events} running={RUNNING_STATES.has(execState)} earlier={data.earlier} onLoadEarlier={data.loadEarlier} loadingEarlier={data.loadingEarlier} /> : <p className="n-empty-line">No execution yet.</p>) : null}
            {activeTab === "evidence" ? (current ? <EvidencePane id={current} /> : <p className="n-empty-line">No execution yet.</p>) : null}
            {activeTab === "changes" && current ? <Changes id={current} files={files} /> : null}
            {activeTab === "preview" && current ? <PreviewPane id={current} modified={data.previewModified} shots={data.shots} shotSrc={data.shotSrc} onZoom={setZoom} /> : null}
            {activeTab === "delivery" && task ? <DeliveryPane task={task} delivery={data.delivery} onChanged={() => { data.reloadAll(); tk.reload(); }} onReview={() => setTab("changes")} /> : null}
            {activeTab === "costs" ? <Costs ticket={t} /> : null}
          </div>
        </div>
        <aside className="ws-side">
          <section className="n-panel ws-card ws-inspector" aria-label="Request facts">
            <div className="nova-sectiontitle"><h2>Details</h2></div>
            <dl className="ws-facts">
              {([
                ["Status", STATUS_LABEL[s] || s],
                ["Priority", t.priority],
                ["Type", t.type_label],
                ["Agent", t.profile_label],
                ["Project", t.project || t.repo || "—"],
                ["Revision", String(t.revision)],
                ["Executions", String(t.executions)],
                ["Cost", money(t.cost_usd)],
                ["Budget", t.budget_usd ? `${money(t.budget_usd)} · ${money(t.budget_left_usd)} left` : "no limit"],
                ["Opened", dateTime(t.created)],
                ["Updated", timeAgo(t.updated)],
              ] as Array<[string, string]>).map(([k, v]) => (
                <div key={k}><dt>{k}</dt><dd>{v}</dd></div>
              ))}
            </dl>
            {t.task_id ? <a className="n-btn is-sm ws-wide" href={`#/agent/${t.task_id}`}><Launch size={14} /> Open execution #{t.task_id}</a> : null}
          </section>
        </aside>
      </div>
      {zoom ? <Lightbox url={zoom.url} caption={zoom.caption} onClose={() => setZoom(null)} /> : null}
    </div>
  );
}

function Composer({ kind, ticket, onClose, onDone }: { kind: "revise" | "question" | "comment"; ticket: TicketDetail; onClose: () => void; onDone: () => void }) {
  const [text, setText] = useState("");
  const [model, setModel] = useState("");
  const [override, setOverride] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const att = useAttachments();
  const over = ticket.budget_usd > 0 && (ticket.budget_left_usd ?? 1) <= 0;
  const label = kind === "revise" ? (ticket.status === "waiting_input" ? "Instructions for the agent" : "What should change?") : kind === "question" ? "Your question" : "Note (only for you, the agent does not see it)";
  const submit = async () => {
    if (!text.trim() || busy) return;
    setBusy(true);
    setError("");
    try {
      if (kind === "comment") await api.commentTicket(ticket.id, text.trim());
      else await api.reviseTicket(ticket.id, { text: text.trim(), attachments: att.items.map((x) => x.id), model: model || undefined, override_budget: override, question: kind === "question" });
      onDone();
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="n-panel tk-composer" aria-label={label}>
      <div className="nova-sectiontitle">
        <h2>{kind === "revise" ? "Request a revision" : kind === "question" ? "Ask a question" : "Private note"}</h2>
        <span><button type="button" className="n-btn is-ghost is-icon is-sm" onClick={onClose} aria-label="Close"><Close size={16} /></button></span>
      </div>
      {kind === "comment" ? <p className="ws-note">Only for you: the agent never reads notes. To tell the agent something, use Revise.</p> : null}
      {kind === "revise" ? <p className="ws-note">The agent keeps the original request, earlier work and attachments; describe only what should change.</p> : null}
      <label className="ag-label" htmlFor="ticket-feedback">{label}</label>
      <textarea id="ticket-feedback" className="n-field tk-feedback" rows={4} value={text} onChange={(e) => setText(e.target.value)} autoFocus />
      {att.chips}
      {error ? <InlineNotification kind="error" lowContrast title="Not sent" subtitle={error} hideCloseButton /> : null}
      <div className="tk-composer-bar">
        {kind !== "comment" ? (
          <>
            {att.input}
            <button type="button" className="n-btn is-ghost is-sm" disabled={att.uploading} onClick={att.open}><AttachmentIcon size={16} /> {att.uploading ? "Uploading…" : "Attach"}</button>
            <select className="n-field tk-model" aria-label="Model for this revision" value={model} onChange={(e) => setModel(e.target.value)}>
              <option value="">Same model ({ticket.model})</option>
              {MODEL_ROLES.map((m) => <option key={m.id} value={m.id}>{m.name} · {m.short}</option>)}
            </select>
            {over ? (
              <label className="tk-override"><input type="checkbox" checked={override} onChange={(e) => setOverride(e.target.checked)} /> Exceed the budget</label>
            ) : null}
          </>
        ) : null}
        <button type="button" className="n-btn is-primary tk-send" disabled={busy || !text.trim()} onClick={() => void submit()}>
          <Send size={16} /> {busy ? "Sending…" : kind === "revise" ? "Send revision" : kind === "question" ? "Ask" : "Save note"}
        </button>
      </div>
    </section>
  );
}

function eventLine(e: TicketEvent): { title: string; detail?: string; tone: string } {
  const d = e.data as Record<string, string | number>;
  switch (e.kind) {
    case "created": return { title: "Request opened", detail: d.title ? String(d.title) : undefined, tone: "accent" };
    case "migrated": return { title: `Imported from execution #${d.task_id}`, tone: "muted" };
    case "status": return { title: `${STATUS_LABEL[String(d.frm)] || d.frm} → ${STATUS_LABEL[String(d.to)] || d.to}`, detail: d.reason ? String(d.reason) : undefined, tone: STATUS_TONE[String(d.to)] || "muted" };
    case "execution": return { title: `Agent ${d.mode === "continued" ? "continued in the same session" : d.mode === "transferred" ? "started a new execution with the context" : "started"} · #${d.task_id}`, detail: d.model ? String(d.model) : undefined, tone: "ok" };
    case "execution_failed": return { title: "The agent could not start", detail: String(d.message || ""), tone: "bad" };
    case "workspace_lost": return { title: `The workspace of execution #${d.task_id} was lost; continuing in a new one`, detail: String(d.message || ""), tone: "warn" };
    case "revision": return { title: `Revision ${d.revision} requested`, detail: String(d.text || ""), tone: "warn" };
    case "question": return { title: "Question for the agent", detail: String(d.text || ""), tone: "accent" };
    case "retry": return { title: "Retry", detail: String(d.text || ""), tone: "accent" };
    case "comment": return { title: "Note", detail: String(d.text || ""), tone: "muted" };
    case "accepted": return { title: "Resolution accepted", detail: d.note ? String(d.note) : undefined, tone: "accent" };
    case "updated": return { title: "Details updated", tone: "muted" };
    default: return { title: e.kind, tone: "muted" };
  }
}

function Timeline({ events, onComment }: { events: TicketEvent[]; onComment: () => void }) {
  return (
    <section className="n-panel ws-card">
      <div className="nova-sectiontitle"><h2>Timeline</h2><span><button type="button" className="ws-link" onClick={onComment}>Private note</button></span></div>
      <ol className="tk-timeline">
        {[...events].reverse().map((e) => {
          const line = eventLine(e);
          return (
            <li key={e.id}>
              <span className={`n-dot is-${line.tone}`} />
              <div>
                <div className="tk-tl-head"><strong>{line.title}</strong><time>{dateTime(e.ts)}</time></div>
                {line.detail ? <p className="tk-tl-detail">{line.detail}</p> : null}
                <small className="tk-dim">{e.actor === "owner" ? "You" : "NOVA"}</small>
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

function Costs({ ticket }: { ticket: TicketDetail }) {
  const execs = [...new Map(ticket.runs.map((r) => [r.task_id, r])).values()];
  return (
    <section className="n-panel ws-card">
      <div className="nova-sectiontitle"><h2>Costs</h2><span>{money(ticket.cost_usd)} total</span></div>
      <ul className="ws-tests">
        {execs.map((r) => (
          <li key={r.task_id}>
            <span className="n-dot is-accent" />
            <code>Execution #{r.task_id} · revision {r.revision} · {r.model || ticket.model}</code>
            <span className="ws-test-st">{money(r.cost_usd)}</span>
          </li>
        ))}
      </ul>
      <p className="ws-note">
        Costs come from NOVA's usage records for each execution. When a revision continues the same agent session, its
        cost is included in that execution. {ticket.budget_usd ? `Budget ${money(ticket.budget_usd)}, ${money(ticket.budget_left_usd)} left.` : "No budget set for this request."}
      </p>
    </section>
  );
}
