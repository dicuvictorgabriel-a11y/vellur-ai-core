import { useState } from "react";
import { Button, InlineNotification } from "@carbon/react";
import { Activity, Book, ColorPalette, Meter, Play, Renew, Roadmap, SettingsAdjust, Version } from "@carbon/icons-react";
import { api } from "../api/client";
import type { AgentToolInfo, AgentToolsState } from "../api/types";
import { LoadError, Loading, PageHeader, SectionTitle } from "../components/Ui";
import { useAsync } from "../hooks";
import { navigate } from "../router";
import { dateTime, errorMessage } from "../utils";

const TOOLS = [
  {
    title: "3D Studio",
    body: "Inspect GLB, glTF, OBJ and STL scenes from a task or this device. Opens the protected studio.",
    href: "#/studio",
    icon: <Play size={20} />,
  },
  {
    title: "GPU control",
    body: "Provider state, session limits, idle policy and the budget that stops paid calls.",
    href: "#/gpu",
    icon: <Meter size={20} />,
  },
  {
    title: "Activity ledger",
    body: "The controller event journal, releases, checks and deliveries.",
    href: "#/activity",
    icon: <Activity size={20} />,
  },
  {
    title: "Theme Studio",
    body: "Ten complete Carbon token sets, first-paint persistence and device light/dark follow.",
    href: "#/themes",
    icon: <ColorPalette size={20} />,
  },
  {
    title: "Project memory",
    body: "Knowledge records that the context bridge gives to the agent.",
    href: "#/library",
    icon: <Book size={20} />,
  },
  {
    title: "Release and rollback",
    body: "Version state, tests, owner approval and the reversible return to the previous release.",
    href: "#/release",
    icon: <Version size={20} />,
  },
  {
    title: "Server settings",
    body: "Budget ceilings, GPU policy, project memory and the write-only GitHub token.",
    href: "#/settings",
    icon: <SettingsAdjust size={20} />,
  },
  {
    title: "Mission Control",
    body: "Objective, next step, studio scenes and self-development runs.",
    href: "#/mission",
    icon: <Roadmap size={20} />,
  },
];

export function ToolsView() {
  return (
    <div className="nova-view">
      <PageHeader
        kicker="NOVA · Tools"
        title="Studios and system"
        description="Creative studios and the operational surfaces behind the workspace."
      />
      <div className="nova-tool-grid">
        {TOOLS.map((tool) => {
          const content = (
            <>
              <span className="nova-tool-icon">{tool.icon}</span>
              <strong>{tool.title}</strong>
              <p>{tool.body}</p>
            </>
          );
          return (
            <button key={tool.title} type="button" className="nova-tool" onClick={() => navigate(tool.href.replace(/^#\//, ""))}>
              {content}
            </button>
          );
        })}
      </div>
      <AgentTools />
      <section className="nova-card">
        <SectionTitle hint="appearance">NOVA interface</SectionTitle>
        <p>
          NOVA's interface is the React app served at <code>/autopilot/</code>. The theme it uses is set in Theme
          Studio and shared with 3D Studio.
        </p>
        <div className="nova-row">
          <Button kind="ghost" href="#/themes" renderIcon={ColorPalette}>Theme Studio</Button>
        </div>
      </section>
    </div>
  );
}

/* ── Agent tools (REA) ───────────────────────────────────────────────────────────────────── */
function ToolCard({ tool, state, onChanged }: { tool: AgentToolInfo; state: AgentToolsState; onChanged: () => void }) {
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const doctor = tool.doctor;
  const enabled = state.settings.agent_tools_rea;
  const web = state.settings.agent_tools_rea_web;
  const run = async (name: string, fn: () => Promise<unknown>) => {
    if (busy) return;
    setBusy(name);
    setError("");
    try {
      await fn();
      onChanged();
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy("");
    }
  };
  const status = !tool.installed ? ["bad", "Not installed"] : !enabled ? ["muted", "Turned off"] : doctor && !doctor.healthy ? ["warn", "Check failed"] : doctor?.healthy ? ["ok", "Ready"] : ["warn", "Installed · not checked"];
  return (
    <section className="nova-card tl-tool" data-testid="tool-rea">
      <div className="tl-head">
        <div>
          <h3>{tool.name}</h3>
          <p className="tl-sub">
            {tool.installed ? `Version ${tool.version || "?"}` : "Not in this agent image"} · {tool.transport || "stdio MCP"} · offered only to requests that ask for application analysis
          </p>
        </div>
        <span className="n-chip"><span className={`n-dot is-${status[0]}`} />{status[1]}</span>
      </div>
      {error ? <InlineNotification kind="error" lowContrast title="Action failed" subtitle={error} hideCloseButton /> : null}
      <ul className="tl-caps" aria-label="Capabilities">
        {tool.capabilities.map((c) => (
          <li key={c.id}>
            <span className={`n-dot is-${c.status === "available" ? "ok" : "muted"}`} />
            <span className="tl-cap-main">
              <b>{c.label}</b>
              {c.missing ? <small>{c.missing}</small> : null}
              {c.dynamic ? <small>Runs the target: needs your permission per request and the switch below.</small> : null}
            </span>
          </li>
        ))}
      </ul>
      <dl className="ws-facts tl-facts">
        <div><dt>MCP check</dt><dd>{doctor ? `${doctor.healthy ? "healthy" : "failed"}${doctor.tools ? ` · ${doctor.tools} tools listed` : ""}${doctor.error ? ` · ${doctor.error}` : ""}` : "never run"}</dd></div>
        <div><dt>Last check</dt><dd>{doctor?.checked_at ? dateTime(doctor.checked_at) : "—"}</dd></div>
        <div><dt>Offered to the agent</dt><dd>{tool.offered_static?.length ?? 0} static tools{web ? ` + ${tool.offered_web_extra?.length ?? 0} browser tools when allowed` : ""} of {tool.catalog_size ?? "?"}</dd></div>
        <div><dt>Never offered</dt><dd>{tool.never_offered?.length ?? 0} (process attach, live runtime observation, build execution)</dd></div>
        <div><dt>Resources</dt><dd>{tool.resources || "—"}</dd></div>
      </dl>
      {doctor?.checks?.length ? (
        <details className="tl-checks">
          <summary>Diagnostics</summary>
          <ul>{doctor.checks.map((c, i) => <li key={i}><span className={`n-dot is-${c.ok ? "ok" : "bad"}`} />{c.name}</li>)}</ul>
        </details>
      ) : null}
      <div className="tl-switches">
        <label className="ag-check">
          <input type="checkbox" checked={enabled} disabled={!!busy} onChange={(e) => void run("rea", () => api.updateSettings({ agent_tools_rea: e.target.checked }))} />
          <span>Allow application analysis requests to use REA</span>
        </label>
        <label className="ag-check">
          <input type="checkbox" checked={web} disabled={!!busy || !enabled} onChange={(e) => void run("web", () => api.updateSettings({ agent_tools_rea_web: e.target.checked }))} />
          <span>Allow analysis of authorized web pages in an isolated browser (off by default)</span>
        </label>
      </div>
      <div className="nova-row">
        <button type="button" className="n-btn is-sm" disabled={!!busy || !tool.installed} onClick={() => void run("doctor", () => api.toolDoctor(tool.id))}>
          <Renew size={14} /> {busy === "doctor" ? "Checking… (up to 2 min)" : "Run MCP check"}
        </button>
      </div>
    </section>
  );
}

function AgentTools() {
  const tools = useAsync(() => api.agentTools(), []);
  return (
    <div className="tl-section">
      <SectionTitle hint="agent capabilities">Agent tools</SectionTitle>
      {tools.loading && !tools.data ? <Loading label="Checking agent tools" /> : null}
      {tools.error ? <LoadError message={tools.error} onRetry={tools.reload} /> : null}
      {tools.data?.error ? <InlineNotification kind="warning" lowContrast title="Agent runner unavailable" subtitle={tools.data.error} hideCloseButton /> : null}
      {tools.data?.tools.map((tool) => <ToolCard key={tool.id} tool={tool} state={tools.data!} onChanged={tools.reload} />)}
      {tools.data && !tools.data.error && !tools.data.tools.length ? <p className="n-empty-line">The agent runner reports no optional tools.</p> : null}
    </div>
  );
}
