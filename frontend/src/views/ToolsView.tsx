import { useState } from "react";
import { SYNAPSE } from "../synapse";
import { InlineNotification } from "@carbon/react";
import { Renew } from "@carbon/icons-react";
import { api } from "../api/client";
import type { AgentToolInfo, AgentToolsState } from "../api/types";
import { LoadError, Loading, PageHeader } from "../components/Ui";
import { useAsync } from "../hooks";
import { dateTime, errorMessage } from "../utils";

/** Agent tools: optional capabilities the coding agent can be given (REA application analysis) and the browser NOVA
 *  uses to verify delivered work before a request can count as done. */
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
      {d && !d.error ? d.tools.map((tool) => tool.id === "browser"
        ? <BrowserCard key={tool.id} tool={tool} state={d} onChanged={tools.reload} />
        : <ToolCard key={tool.id} tool={tool} state={d} onChanged={tools.reload} />) : null}
      {d && !d.error && !d.tools.length ? <p className="n-empty-line">The agent runner reports no optional tools.</p> : null}
    </div>
  );
}

/* ── Browser verification (quality gate) ─────────────────────────────────────────────────── */
function BrowserCard({ tool, state, onChanged }: { tool: AgentToolInfo; state: AgentToolsState; onChanged: () => void }) {
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const doctor = tool.doctor;
  const gate = state.settings.agent_quality_gate ?? true;
  const corrections = state.settings.agent_quality_corrections ?? 2;
  const workflow = state.settings.agent_workflow_intelligence ?? true;
  const design = state.settings.agent_design_intelligence ?? true;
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
  const status = !tool.installed ? ["bad", "No browser"] : doctor && !doctor.healthy ? ["warn", "Check failed"] : doctor?.healthy ? ["ok", "Ready"] : ["warn", "Installed · not checked"];
  return (
    <section className="nova-card tl-tool" data-testid="tool-browser">
      <div className="tl-head">
        <div>
          <h3>{tool.name}</h3>
          <p className="tl-sub">
            {tool.installed ? `Chromium ${doctor?.version || tool.version || ""}` : "Not in this agent image"} · {tool.transport || "headless, inside the agent container"}
          </p>
        </div>
        <span className="n-chip"><span className={`n-dot is-${status[0]}`} />{status[1]}</span>
      </div>
      {!tool.installed ? (
        <InlineNotification kind="warning" lowContrast title="Pages cannot be verified" subtitle="Without a browser, requests that need a page, a 3D view or a mobile layout end as unverified, never as done." hideCloseButton />
      ) : null}
      {error ? <InlineNotification kind="error" lowContrast title="Action failed" subtitle={error} hideCloseButton /> : null}
      <ul className="tl-caps" aria-label="Capabilities">
        {tool.capabilities.map((c) => (
          <li key={c.id}>
            <span className={`n-dot is-${c.status === "available" ? "ok" : "muted"}`} />
            <span className="tl-cap-main"><b>{c.label}</b>{c.missing ? <small>{c.missing}</small> : null}</span>
          </li>
        ))}
      </ul>
      <dl className="ws-facts tl-facts">
        <div><dt>Browser check</dt><dd>{doctor ? `${doctor.healthy ? "healthy" : "failed"}${doctor.error ? ` · ${doctor.error}` : ""}` : "never run"}</dd></div>
        <div><dt>WebGL2</dt><dd>{doctor?.webgl2 ? (doctor.webgl2.supported ? `yes${doctor.webgl2.renderer ? ` · ${doctor.webgl2.renderer}` : ""}` : "not supported") : "—"}</dd></div>
        <div><dt>Test page drawn</dt><dd>{doctor ? (doctor.rendered ? `yes · ${doctor.screenshots?.length ?? 0} screenshots (desktop + phone)` : "no") : "—"}</dd></div>
        <div><dt>Last check</dt><dd>{doctor?.checked_at ? dateTime(doctor.checked_at) : "—"}</dd></div>
      </dl>
      <div className="tl-switches">
        <label className="ag-check">
          <input type="checkbox" checked={gate} disabled={!!busy} onChange={(e) => void run("gate", () => api.updateSettings({ agent_quality_gate: e.target.checked }))} />
          <span>Verify every result before it can count as done (recommended)</span>
        </label>
        <label className="ag-check">
          <span>Automatic corrections when verification fails</span>
          <select value={corrections} disabled={SYNAPSE || !!busy || !gate} aria-label="Automatic corrections"
                  onChange={(e) => void run("corr", () => api.updateSettings({ agent_quality_corrections: Number(e.target.value) }))}>
            {[0, 1, 2, 3].map((n) => <option key={n} value={n}>{n === 0 ? "none" : `up to ${n}`}</option>)}
          </select>
        </label>
        <label className="ag-check">
          <input type="checkbox" checked={workflow} disabled={SYNAPSE || !!busy} onChange={(e) => void run("workflow", () => api.updateSettings({ agent_workflow_intelligence: e.target.checked }))} />
          <span>Adapt the way of working to each request and give the agent only the skills it needs (recommended)</span>
        </label>
        <label className="ag-check">
          <input type="checkbox" checked={design} disabled={SYNAPSE || !!busy || !workflow} onChange={(e) => void run("design", () => api.updateSettings({ agent_design_intelligence: e.target.checked }))} />
          <span>Design rules for visual work, and NOVA's design detector on changed pages (advice, never a failure)</span>
        </label>
      </div>
      <div className="nova-row">
        <button type="button" className="n-btn is-sm" disabled={!!busy || !tool.installed} onClick={() => void run("doctor", () => api.toolDoctor(tool.id))}>
          <Renew size={14} /> {busy === "doctor" ? "Checking… (up to 2 min)" : "Run browser check"}
        </button>
      </div>
    </section>
  );
}
