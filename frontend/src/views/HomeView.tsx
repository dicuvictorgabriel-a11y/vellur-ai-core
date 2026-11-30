import { useMemo, useState } from "react";
import {
  ArrowRight,
  Chat,
  ChevronDown,
  Close,
  Folder,
  Meter,
  Money,
  Activity as ActivityIcon,
  Send,
  Dashboard,
  Task,
} from "@carbon/icons-react";
import { api } from "../api/client";
import type { Status } from "../api/types";
import { classifyTickets, formatAcked, parseAcked, type TicketAttention } from "../attention";
import { Pearl, greeting, useIdentity } from "../components/Pearl";
import { Loading } from "../components/Ui";
import { setHandoff } from "../handoff";
import { useAsync } from "../hooks";
import { STATUS_LABEL } from "./ServiceDeskView";
import { RUNNING_STATES, useLive } from "../live";
import { navigate } from "../router";
import { duration, money, percent, timeAgo } from "../utils";

export function HomeView() {
  const identity = useIdentity();
  const live = useLive();
  const costs = useAsync(() => api.costs(), []);
  const conversations = useAsync(() => api.conversations(), []);
  const timeline = useAsync(() => api.timeline("limit=6"), []);
  const projects = useAsync(() => api.projects(), []);
  const [ackOverride, setAckOverride] = useState<Set<number> | null>(null);

  const acked = ackOverride ?? parseAcked(live.status?.settings?.ui_attention_ack);
  const tasks = live.agent?.tasks ?? [];
  const tickets = live.tickets?.tickets ?? [];
  const items = useMemo(() => classifyTickets(tickets, acked), [tickets, acked]);
  const s = live.status;

  const acknowledge = (id: number) => {
    const next = new Set(acked);
    next.add(id);
    setAckOverride(next);
    void api.updateSettings({ ui_attention_ack: formatAcked(next) }).catch(() => setAckOverride(null));
  };

  if (live.loading && !s) return <Loading label="Reading controller state" />;

  return (
    <div className="nova-view mc">
      <header className="mc-head">
        <span className="n-eyebrow"><span className="mc-rule" />Mission Control</span>
        <h1 className="n-title">{greeting(identity.name)}</h1>
        <p className="n-sub">Your AI development and production workspace.</p>
      </header>

      <div className="mc-grid">
        <section className="mc-kpis" aria-label="System at a glance">
          {s ? <Kpis status={s} tasks={tickets.filter((t) => !["closed", "cancelled", "resolved"].includes(t.status)).length} running={tasks.filter((t) => RUNNING_STATES.has(String(t.state))).length} /> : null}
        </section>

        <Composer seed={identity.seed} available={Boolean(live.agent?.available)} why={String(live.agent?.why || "")} />

        <Attention items={items} loading={live.loading && !live.tickets} onAck={acknowledge} />

        <section className="n-panel mc-panel mc-continue" aria-label="Continue">
          <div className="nova-sectiontitle"><h2>Continue</h2><span><a href="#/chat">All conversations</a></span></div>
          <ul className="n-list">
            {(conversations.data?.conversations ?? []).slice(0, 3).map((c) => (
              <li key={`c${c.id}`}>
                <a className="n-row" href={`#/chat/${c.id}`}>
                  <span className="n-icon-badge"><Chat size={16} /></span>
                  <span className="n-row-main"><strong>{c.title || `Conversation ${c.id}`}</strong><small>Conversation · {timeAgo(c.updated)}</small></span>
                  <ArrowRight size={16} className="mc-go" />
                </a>
              </li>
            ))}
            {[...tickets]
              .sort((a, b) => Number(b.updated || 0) - Number(a.updated || 0))
              .slice(0, 3)
              .map((t) => (
                <li key={`t${t.id}`}>
                  <a className="n-row" href={`#/desk/${t.id}`}>
                    <span className="n-icon-badge"><Task size={16} /></span>
                    <span className="n-row-main"><strong>{t.title}</strong><small>{t.number} · {STATUS_LABEL[t.status] || t.status} · {timeAgo(t.updated)}</small></span>
                    <ArrowRight size={16} className="mc-go" />
                  </a>
                </li>
              ))}
          </ul>
          {!conversations.loading && !(conversations.data?.conversations ?? []).length && !tickets.length ? (
            <p className="n-empty-line">Nothing to continue yet. Start a conversation or give the agent a task.</p>
          ) : null}
          {(projects.data?.projects ?? []).length ? (
            <>
              <div className="nova-sectiontitle mc-subtitle"><h2>Projects</h2><span><a href="#/project">All projects</a></span></div>
              <div className="mc-projects">
                {(projects.data?.projects ?? []).slice(0, 4).map((p) => (
                  <a key={p.repo} className="mc-project n-control" href={`#/project/${encodeURIComponent(p.repo)}`}>
                    <Folder size={16} />
                    <span><strong>{p.name}</strong><small>{p.tasks} task{p.tasks === 1 ? "" : "s"} · {timeAgo(p.updated)}</small></span>
                  </a>
                ))}
              </div>
            </>
          ) : null}
        </section>

        <SpendPanel days={costs.data?.by_day ?? []} budget={s?.budget} loading={costs.loading && !costs.data} />

        <section className="n-panel mc-panel mc-activity" aria-label="Recent activity">
          <div className="nova-sectiontitle"><h2>Recent activity</h2><span><a href="#/activity">Activity</a></span></div>
          {timeline.loading && !timeline.data ? <Loading label="Reading activity" /> : null}
          <ul className="mc-feed">
            {(timeline.data?.events ?? []).slice(0, 6).map((e) => (
              <li key={e.id}>
                <span className={`n-dot ${e.outcome === "failed" ? "is-bad" : e.outcome === "done" || e.outcome === "completed" ? "is-ok" : "is-accent"}`} />
                <span className="mc-feed-text">{e.title}</span>
                <time>{timeAgo(e.occurred_at)}</time>
              </li>
            ))}
          </ul>
          {!timeline.loading && !(timeline.data?.events ?? []).length ? <p className="n-empty-line">No activity recorded yet.</p> : null}
        </section>
      </div>
    </div>
  );
}

function Kpis({ status: s, tasks, running }: { status: Status; tasks: number; running: number }) {
  const session = s.session;
  const pct = Math.min(100, Math.max(0, Number(s.budget.percent) || 0));
  return (
    <>
      <a className="n-tile is-feature mc-kpi" href="#/gpu">
        <span className="mc-kpi-head"><Dashboard size={16} />Controller</span>
        <strong className="mc-kpi-value">
          <span className={`n-dot ${s.phase === "offline" ? "is-bad" : "is-ok"}`} />
          {s.phase.charAt(0).toUpperCase() + s.phase.slice(1)}
        </strong>
        <span className="mc-kpi-sub">{s.live_mode ? "Live actions enabled" : "Dry run · paid starts blocked"}</span>
      </a>
      <a className="n-tile mc-kpi" href="#/gpu">
        <span className="mc-kpi-head"><Meter size={16} />GPU session</span>
        <strong className="mc-kpi-value">{session ? String(session.gpu || session.provider || "Active") : "None"}</strong>
        <span className="mc-kpi-sub">
          {session ? `${duration(s.idle_shutdown_in_s)} to idle stop` : s.provider.display}
        </span>
      </a>
      <a className="n-tile mc-kpi" href="#/wallet">
        <span className="mc-kpi-head"><Money size={16} />Month spend</span>
        <strong className="mc-kpi-value n-num">{money(s.budget.total_usd)}</strong>
        <span className="n-progress" aria-label={`${percent(pct)} of the monthly budget`}><span style={{ width: `${pct}%` }} /></span>
        <span className="mc-kpi-sub">{percent(pct)} of {money(s.budget.budget_usd, 0)}</span>
      </a>
      <a className="n-tile mc-kpi" href="#/desk">
        <span className="mc-kpi-head"><Task size={16} />Open requests</span>
        <strong className="mc-kpi-value n-num">{tasks}</strong>
        <span className="mc-kpi-sub">{running ? `${running} agent${running === 1 ? "" : "s"} working now` : "No agent working"}</span>
      </a>
    </>
  );
}

function Composer({ seed, available, why }: { seed: number; available: boolean; why: string }) {
  const [text, setText] = useState("");
  const go = (target: "chat" | "task") => {
    const value = text.trim();
    if (value) setHandoff(target, { text: value, source: "Mission Control" });
    navigate(target === "chat" ? "chat/new" : "desk/new");
  };
  return (
    <section className="n-panel mc-composer" aria-label="Ask NOVA or delegate a task">
      <div className="mc-orb">{seed ? <Pearl seed={seed} /> : <span className="mc-orb-blank" />}</div>
      <strong className="mc-composer-name">NOVA</strong>
      <span className="mc-composer-role">AI development agent</span>
      <span className="n-chip mc-ready" title={available ? "" : why}>
        <span className={`n-dot ${available ? "is-ok" : "is-warn"}`} />
        {available ? "Ready" : "Agent unavailable"}
      </span>
      <div className="mc-input n-control">
        <textarea
          id="mc-composer-input"
          aria-label="Ask anything or describe a task"
          placeholder="Ask anything or give me a task…"
          rows={3}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) go("chat");
          }}
        />
        <div className="mc-input-actions">
          <button type="button" className="n-btn is-sm" onClick={() => go("task")}>
            <Task size={16} /> New request
          </button>
          <button type="button" className="n-btn is-sm is-primary" onClick={() => go("chat")} aria-label="Ask in chat">
            <Send size={16} /> Ask
          </button>
        </div>
      </div>
    </section>
  );
}

function Attention({ items, loading, onAck }: { items: TicketAttention[]; loading: boolean; onAck: (id: number) => void }) {
  const [open, setOpen] = useState<number | null>(null);
  const [showHistory, setShowHistory] = useState(false);
  const now = items.filter((i) => i.group !== "history");
  const history = items.filter((i) => i.group === "history");
  const counts = {
    active: now.filter((i) => i.group === "active").length,
    review: now.filter((i) => i.group === "review").length,
    failure: now.filter((i) => i.group === "failure").length,
  };
  return (
    <section className="n-panel mc-panel mc-attention" aria-label="Needs you">
      <div className="nova-sectiontitle">
        <h2>{now.length ? "Needs you" : "All clear"}</h2>
        <span className="mc-attn-counts">
          {counts.active ? <span className="n-chip"><span className="n-dot is-ok is-live" />{counts.active} running</span> : null}
          {counts.review ? <span className="n-chip"><span className="n-dot is-warn" />{counts.review} to review</span> : null}
          {counts.failure ? <span className="n-chip"><span className="n-dot is-bad" />{counts.failure} failed</span> : null}
        </span>
      </div>
      {loading ? <Loading label="Reading agent tasks" /> : null}
      {!loading && !now.length ? (
        <p className="n-empty-line">Nothing is running or waiting for you.</p>
      ) : null}
      <ul className="n-list mc-attn-list">
        {now.slice(0, 5).map((item) => (
          <AttentionRow key={item.ticket.id} item={item} open={open === item.ticket.id} onToggle={() => setOpen(open === item.ticket.id ? null : item.ticket.id)} onAck={onAck} />
        ))}
      </ul>
      {history.length ? (
        <div className="mc-history">
          <button type="button" className="mc-history-toggle" aria-expanded={showHistory} onClick={() => setShowHistory(!showHistory)}>
            <ChevronDown size={16} className={showHistory ? "is-open" : undefined} />
            {history.length} older or acknowledged item{history.length === 1 ? "" : "s"}
          </button>
          {showHistory ? (
            <ul className="n-list mc-attn-list is-history">
              {history.slice(0, 12).map((item) => (
                <AttentionRow key={item.ticket.id} item={item} open={open === item.ticket.id} onToggle={() => setOpen(open === item.ticket.id ? null : item.ticket.id)} />
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}

function AttentionRow({ item, open, onToggle, onAck }: { item: TicketAttention; open: boolean; onToggle: () => void; onAck?: (id: number) => void }) {
  const t = item.ticket;
  return (
    <li className={`mc-attn is-${item.tone}`}>
      <div className="mc-attn-line">
        <a className="n-row" href={`#/desk/${t.id}`}>
          <span className={`n-dot is-${item.tone}${item.group === "active" ? " is-live" : ""}`} />
          <span className="n-row-main">
            <strong>{t.title}</strong>
            <small>
              <b>{item.label}</b> · {t.number} · {item.summary} · {timeAgo(t.updated)}
            </small>
          </span>
        </a>
        {item.raw ? (
          <button type="button" className="n-btn is-ghost is-icon is-sm" aria-expanded={open} onClick={onToggle} aria-label="Technical details">
            <ActivityIcon size={16} />
          </button>
        ) : null}
        {onAck && item.group !== "active" ? (
          <button type="button" className="n-btn is-ghost is-icon is-sm" onClick={() => onAck(t.id)} aria-label={`Dismiss ${t.title}`} title="Dismiss (stays in history)">
            <Close size={16} />
          </button>
        ) : null}
      </div>
      {open && item.raw ? <pre className="mc-attn-raw n-quiet">{item.raw}</pre> : null}
    </li>
  );
}

function SpendPanel({ days, budget, loading }: { days: Array<{ day: string; cost_usd: number; requests: number }>; budget?: Status["budget"]; loading: boolean }) {
  const series = days.slice(-31);
  const max = Math.max(0.01, ...series.map((d) => d.cost_usd));
  const total = series.reduce((sum, d) => sum + d.cost_usd, 0);
  const requests = series.reduce((sum, d) => sum + d.requests, 0);
  return (
    <section className="n-panel mc-panel mc-spend" aria-label="Spend this month">
      <div className="nova-sectiontitle"><h2>Spend · this month</h2><span><a href="#/costs">Costs</a></span></div>
      <div className="mc-spend-head">
        <strong className="n-num">{money(budget?.total_usd ?? total)}</strong>
        <small>{requests} requests · {money(budget?.remaining_usd)} left</small>
      </div>
      {loading ? <Loading label="Reading costs" /> : null}
      {series.length ? (
        <div className="mc-bars" role="img" aria-label={`Daily spend over ${series.length} days, highest ${money(max)}`}>
          {series.map((d) => (
            <span key={d.day} className="mc-bar" style={{ blockSize: `${Math.max(3, (d.cost_usd / max) * 100)}%` }} title={`${d.day}: ${money(d.cost_usd)} · ${d.requests} requests`} />
          ))}
        </div>
      ) : !loading ? (
        <p className="n-empty-line">No metered requests this month.</p>
      ) : null}
      {series.length ? (
        <div className="mc-bars-axis"><span>{series[0].day.slice(5)}</span><span>max {money(max)}</span><span>{series[series.length - 1].day.slice(5)}</span></div>
      ) : null}
    </section>
  );
}
