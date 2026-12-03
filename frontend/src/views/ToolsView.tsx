import { useState } from "react";
import { InlineNotification } from "@carbon/react";
import { Renew } from "@carbon/icons-react";
import { api } from "../api/client";
import type { AgentToolInfo, AgentToolsState } from "../api/types";
import { LoadError, Loading, PageHeader } from "../components/Ui";
import { useAsync } from "../hooks";
import { dateTime, errorMessage } from "../utils";

/** Agent tools: optional capabilities the coding agent can be given (today: REA application analysis). */
export function ToolsView() {
  return (
    <div className="nova-view">
      <PageHeader
        kicker="Settings · Agent tools"
        title="Agent tools"
        description="Optional capabilities for the agent. They start only for requests that ask for them."
      />
      <AgentTools />
    </div>
  );
}

/* ── Agent tools (REA) ───────────────────────────────────────────────────────────────────── */
const REA_PLACEHOLDER: AgentToolInfo = { id: "rea", name: "REA — Reverse Engineer Anything", installed: false, version: "", capabilities: [] };

function ToolCard({ tool, state, onChanged, problem = "" }: { tool: AgentToolInfo; state: AgentToolsState; onChanged: () => void; problem?: string }) {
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
  const status = problem ? ["warn", state.runner === "outdated" ? "Agent update needed" : "Unavailable"] : !tool.installed ? ["bad", "Not installed"] : !enabled ? ["muted", "Turned off"] : doctor && !doctor.healthy ? ["warn", "Check failed"] : doctor?.healthy ? ["ok", "Ready"] : ["warn", "Installed · not checked"];
  return (
    <section className="nova-card tl-tool" data-testid="tool-rea">
      <div className="tl-head">
        <div>
          <h3>{tool.name}</h3>
          <p className="tl-sub">
            {problem ? "Status unknown" : tool.installed ? `Version ${tool.version || "?"}` : "Not in this agent image"} · {tool.transport || "stdio MCP"} · offered only to requests that ask for application analysis
          </p>
        </div>
        <span className="n-chip"><span className={`n-dot is-${status[0]}`} />{status[1]}</span>
      </div>
      {problem ? (
        <InlineNotification kind="warning" lowContrast title={state.runner === "outdated" ? "The agent on the server needs its update" : "Agent workspace unavailable"} subtitle={problem} hideCloseButton />
      ) : null}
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
      {problem ? null : <dl className="ws-facts tl-facts">
        <div><dt>MCP check</dt><dd>{doctor ? `${doctor.healthy ? "healthy" : "failed"}${doctor.tools ? ` · ${doctor.tools} tools listed` : ""}${doctor.error ? ` · ${doctor.error}` : ""}` : "never run"}</dd></div>
        <div><dt>Last check</dt><dd>{doctor?.checked_at ? dateTime(doctor.checked_at) : "—"}</dd></div>
        <div><dt>Offered to the agent</dt><dd>{tool.offered_static?.length ?? 0} static tools{web ? ` + ${tool.offered_web_extra?.length ?? 0} browser tools when allowed` : ""} of {tool.catalog_size ?? "?"}</dd></div>
        <div><dt>Never offered</dt><dd>{tool.never_offered?.length ?? 0} (process attach, live runtime observation, build execution)</dd></div>
        <div><dt>Resources</dt><dd>{tool.resources || "—"}</dd></div>
      </dl>}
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
        <button type="button" className="n-btn is-sm" disabled={!!busy || !tool.installed || !!problem} onClick={() => void run("doctor", () => api.toolDoctor(tool.id))}>
          <Renew size={14} /> {busy === "doctor" ? "Checking… (up to 2 min)" : "Run MCP check"}
        </button>
      </div>
    </section>
  );
}

function AgentTools() {
  const tools = useAsync(() => api.agentTools(), []);
  const d = tools.data;
  return (
    <div className="tl-section">
      {tools.loading && !d ? <Loading label="Checking agent tools" /> : null}
      {tools.error ? <LoadError message={tools.error} onRetry={tools.reload} /> : null}
      {d && d.error ? <ToolCard tool={REA_PLACEHOLDER} state={d} onChanged={tools.reload} problem={d.error} /> : null}
      {d && !d.error ? d.tools.map((tool) => <ToolCard key={tool.id} tool={tool} state={d} onChanged={tools.reload} />) : null}
      {d && !d.error && !d.tools.length ? <p className="n-empty-line">The agent runner reports no optional tools.</p> : null}
    </div>
  );
}
