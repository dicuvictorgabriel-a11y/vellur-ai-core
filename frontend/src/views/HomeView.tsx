import { Button, Tag } from "@carbon/react";
import { Add, ArrowRight, Bot, Chat, Meter, Money, Play } from "@carbon/icons-react";
import { api } from "../api/client";
import type { AgentTask } from "../api/types";
import { Pearl, greeting, useIdentity } from "../components/Pearl";
import { EmptyState, LoadError, Loading, PageHeader, SectionTitle, Stat } from "../components/Ui";
import { useAsync } from "../hooks";
import { navigate } from "../router";
import { dateTime, duration, money, num, percent, tagType, timeAgo } from "../utils";

type Task = AgentTask;

const RUNNING = new Set(["running", "working", "started", "publishing", "cancelling", "queued"]);
const FAILED = new Set(["failed", "timeout", "over_budget"]);

/** Groups real task records by what the owner should do next. Nothing is inferred beyond the stored fields. */
function classify(task: Task): { kind: string; label: string; detail: string; tone: "ok" | "warn" | "bad" | "info" } | null {
  const state = String(task.state || "");
  if (RUNNING.has(state)) return { kind: "running", label: "Running", detail: "The agent is working on it", tone: "ok" };
  if (FAILED.has(state)) return { kind: "failed", label: "Needs a decision", detail: String(task.error || "The run stopped before finishing"), tone: "bad" };
  if (state === "done" && Number(task.files_changed || 0) > 0 && !task.pr_url)
    return { kind: "review", label: "Ready to review", detail: `${task.files_changed} changed files, not published yet`, tone: "warn" };
  if (state === "done" && task.pr_url) return { kind: "published", label: "Pull request open", detail: "Merge it on GitHub, then approve the release", tone: "info" };
  return null;
}

function Attention({ tasks, loading }: { tasks: Task[]; loading: boolean }) {
  const items = [...tasks]
    .sort((a, b) => Number(b.updated ?? 0) - Number(a.updated ?? 0))
    .map((task) => ({ task, c: classify(task) }))
    .filter((x): x is { task: Task; c: NonNullable<ReturnType<typeof classify>> } => x.c !== null);
  const order = ["failed", "review", "running", "published"];
  items.sort((a, b) => order.indexOf(a.c.kind) - order.indexOf(b.c.kind));
  const shown = items.slice(0, 4);
  return (
    <section className="nova-attention" aria-label="Needs your attention">
      <h2 className="nova-attention-title">{shown.length ? "Needs your attention" : "All clear"}</h2>
      {loading ? <Loading label="Reading agent tasks" /> : null}
      {!loading && shown.length === 0 ? (
        <p className="nova-note">Nothing is running or waiting for you. Start a conversation or give the agent a task.</p>
      ) : null}
      <div className="nova-attention-grid">
        {shown.map(({ task, c }) => (
          <a key={task.id} href={`#/agent/${task.id}`} className={`nova-attention-item is-${c.tone}`}>
            <span className="nova-attention-state">{c.label}</span>
            <strong>{task.title || task.prompt || `Task ${task.id}`}</strong>
            <small>{c.detail}</small>
            <small className="nova-attention-meta">
              {task.repo || "no repository"} · {timeAgo(task.updated)}
            </small>
          </a>
        ))}
      </div>
    </section>
  );
}

export function HomeView() {
  const identity = useIdentity();
  const status = useAsync(() => api.status(), []);
  const agent = useAsync(() => api.agent(), []);
  const projects = useAsync(() => api.projects(), []);
  const release = useAsync(() => api.release(), []);

  if (status.loading && !status.data) return <Loading label="Reading controller state" />;
  if (status.error && !status.data) return <LoadError message={status.error} onRetry={status.reload} />;

  const s = status.data!;
  const tasks = agent.data?.tasks ?? [];
  const running = tasks.filter((task) => ["running", "working", "started"].includes(String(task.state))).length;
  const recent = [...tasks].sort((a, b) => Number(b.updated ?? 0) - Number(a.updated ?? 0)).slice(0, 5);
  const session = s.session;

  return (
    <div className="nova-view">
      <div className="nova-hero">
        {identity.seed ? <Pearl seed={identity.seed} /> : null}
        <PageHeader
          kicker="NOVA · Mission control"
          title={greeting(identity.name)}
        description="What needs you first, then everything that is running. Press Ctrl K (or Search) to go anywhere."
        actions={
          <>
            <Button kind="primary" renderIcon={Chat} onClick={() => navigate("chat")}>
              New conversation
            </Button>
            <Button kind="tertiary" renderIcon={Add} onClick={() => navigate("agent/new")}>
              Give the agent a task
            </Button>
          </>
        }
        />
      </div>

      <Attention tasks={tasks} loading={agent.loading && !agent.data} />

      <section className="nova-stat-grid" aria-label="System at a glance">
        <Stat
          label="Controller"
          value={<Tag type={tagType(s.phase)}>{s.phase}</Tag>}
          detail={s.live_mode ? "Live actions enabled" : "Dry run — no paid starts"}
          tone={s.phase === "offline" ? "bad" : "ok"}
        />
        <Stat
          label="GPU session"
          value={session ? String(session.gpu || session.provider || "active") : "None"}
          detail={
            session
              ? `${duration(s.idle_shutdown_in_s)} to idle stop · ${money(session.price_per_hour ?? session.rate_usd_per_hour, 2)}/h`
              : s.provider.display
          }
          tone={session ? "ok" : "warn"}
        />
        <Stat
          label="Month spend"
          value={money(s.budget.total_usd)}
          detail={`${percent(s.budget.percent)} of ${money(s.budget.budget_usd, 0)} · ${money(s.budget.remaining_usd)} left`}
          tone={s.budget.percent > 85 ? "bad" : "accent"}
        />
        <Stat label="Agent tasks" value={num(tasks.length)} detail={`${running} running now`} tone={running ? "ok" : undefined} />
      </section>

      <div className="nova-columns">
        <section className="nova-card nova-span-2">
          <SectionTitle hint={<a href="#/agent">All tasks</a>}>Agent work</SectionTitle>
          {agent.error ? <LoadError message={agent.error} onRetry={agent.reload} /> : null}
          {recent.length === 0 ? (
            <EmptyState
              title="No agent tasks yet"
              detail="Describe a change; the agent runs in an isolated workspace and reports files, tests and outcome."
              action={
                <Button size="sm" renderIcon={Play} onClick={() => navigate("agent/new")}>
                  Start a task
                </Button>
              }
            />
          ) : (
            <ul className="nova-list">
              {recent.map((task) => (
                <li key={task.id}>
                  <a href={`#/agent/${task.id}`} className="nova-list-row">
                    <span className="nova-list-main">
                      <strong>{task.prompt || `Task ${task.id}`}</strong>
                      <small>
                        {task.repo || "no repository"} · {timeAgo(task.updated)}
                      </small>
                    </span>
                    <Tag type={tagType(task.state)}>{task.state || "unknown"}</Tag>
                    {task.outcome ? <Tag type={tagType(task.outcome)}>{task.outcome}</Tag> : null}
                    <ArrowRight size={16} />
                  </a>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="nova-card">
          <SectionTitle hint={<a href="#/gpu">GPU</a>}>Inference</SectionTitle>
          <dl className="nova-kv">
            <div>
              <dt>Provider</dt>
              <dd>{s.provider.display}</dd>
            </div>
            <div>
              <dt>Requests in flight</dt>
              <dd>{s.inflight}</dd>
            </div>
            <div>
              <dt>Queued</dt>
              <dd>{s.queued}</dd>
            </div>
            <div>
              <dt>Idle policy</dt>
              <dd>{s.settings.idle_timeout_min ?? "—"} min</dd>
            </div>
            <div>
              <dt>Protected until</dt>
              <dd>{s.protected_until ? dateTime(s.protected_until) : "—"}</dd>
            </div>
            <div>
              <dt>Explain</dt>
              <dd>{s.explain || "—"}</dd>
            </div>
          </dl>
          <Button kind="tertiary" size="sm" renderIcon={Meter} onClick={() => navigate("gpu")}>
            Open GPU control
          </Button>
        </section>

        <section className="nova-card">
          <SectionTitle hint={<a href="#/project">Projects</a>}>Projects</SectionTitle>
          {projects.data?.projects.length ? (
            <ul className="nova-list compact">
              {projects.data.projects.slice(0, 5).map((project) => (
                <li key={project.repo}>
                  <a className="nova-list-row" href={`#/project/${encodeURIComponent(project.repo)}`}>
                    <span className="nova-list-main">
                      <strong>{project.name}</strong>
                      <small>
                        {project.tasks} tasks · {project.knowledge ?? 0} knowledge records
                      </small>
                    </span>
                    <ArrowRight size={16} />
                  </a>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState title="No projects yet" detail="Projects appear after the first agent task or knowledge record." />
          )}
        </section>

        <section className="nova-card nova-span-2">
          <SectionTitle hint={<a href="#/costs">Costs</a>}>Money this month</SectionTitle>
          <div className="nova-money">
            <div>
              <span>Total</span>
              <strong>{money(s.budget.total_usd)}</strong>
            </div>
            <div>
              <span>Confirmed</span>
              <strong>{money(s.budget.confirmed_usd)}</strong>
            </div>
            <div>
              <span>Estimated</span>
              <strong>{money(s.budget.estimated_unconfirmed_usd)}</strong>
            </div>
            <div>
              <span>Remaining</span>
              <strong>{money(s.budget.remaining_usd)}</strong>
            </div>
          </div>
          <div className="nova-meter" aria-label={`${percent(s.budget.percent)} of budget used`}>
            <span style={{ width: `${Math.min(100, Math.max(0, s.budget.percent))}%` }} />
          </div>
          <div className="nova-row">
            <Button kind="ghost" size="sm" renderIcon={Money} onClick={() => navigate("costs")}>
              Cost ledger
            </Button>
            <Button kind="ghost" size="sm" renderIcon={Bot} onClick={() => navigate("models")}>
              Model routes
            </Button>
          </div>
        </section>

        <section className="nova-card">
          <SectionTitle hint={<a href="#/activity">Activity</a>}>Release</SectionTitle>
          {release.data ? (
            <dl className="nova-kv">
              <div>
                <dt>Installed</dt>
                <dd>{release.data.installed || "not reported"}</dd>
              </div>
              <div>
                <dt>Approved</dt>
                <dd>{release.data.approved || "no pending approval"}</dd>
              </div>
              <div>
                <dt>Branch</dt>
                <dd>
                  {release.data.repo} · {release.data.branch}
                </dd>
              </div>
              <div>
                <dt>Latest</dt>
                <dd>{release.data.latest?.message || release.data.error || "GitHub not checked"}</dd>
              </div>
            </dl>
          ) : release.loading ? (
            <Loading label="Checking release" />
          ) : (
            <LoadError message={release.error} onRetry={release.reload} />
          )}
        </section>
      </div>
    </div>
  );
}
