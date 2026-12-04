import { useEffect, useState } from "react";
import { InlineNotification } from "@carbon/react";
import { Download, Renew } from "@carbon/icons-react";
import { API_BASE, api } from "../api/client";
import type { XboxStatus } from "../api/types";
import { LoadError, Loading, PageHeader } from "../components/Ui";
import { useAsync } from "../hooks";
import { dateTime, errorMessage, timeAgo } from "../utils";
import { CONSOLE_STATE, XboxStages } from "./agent/XboxParts";

/** Settings → Xbox console: the console's local address, the home relay, NOVA's signing certificate, diagnostics. */
export function XboxView() {
  const st = useAsync(() => api.xbox(), []);
  const s = st.data;
  return (
    <div className="nova-view xb-view">
      <PageHeader
        kicker="Settings · Xbox console"
        title="Xbox console"
        description="NOVA builds native games for your Xbox in Developer Mode and installs them through a relay on a PC in your home. The console is never exposed to the internet."
      />
      {st.loading && !s ? <Loading label="Reading the console status" /> : null}
      {st.error ? <LoadError message={st.error} onRetry={st.reload} /> : null}
      {s ? <Body s={s} reload={st.reload} /> : null}
    </div>
  );
}

function Body({ s, reload }: { s: XboxStatus; reload: () => void }) {
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [host, setHost] = useState(s.console.host);
  const [port, setPort] = useState(String(s.console.port || 11443));
  const [pin, setPin] = useState(s.console.pin_sha256);
  const [code, setCode] = useState<{ code: string; expires: number } | null>(null);
  useEffect(() => {
    setHost(s.console.host);
    setPort(String(s.console.port || 11443));
    setPin(s.console.pin_sha256);
  }, [s.console.host, s.console.port, s.console.pin_sha256]);
  const run = async (name: string, fn: () => Promise<unknown>) => {
    if (busy) return;
    setBusy(name);
    setError("");
    try {
      await fn();
      reload();
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy("");
    }
  };
  const [tone, label] = CONSOLE_STATE[s.state];
  const d = s.diagnostics || {};
  return (
    <>
      {error ? <InlineNotification kind="error" lowContrast title="Action failed" subtitle={error} hideCloseButton /> : null}
      <section className="n-panel ws-card" aria-label="Console status" data-testid="xbox-status">
        <div className="nova-sectiontitle">
          <h2>Status</h2>
          <span>
            <span className="n-chip"><span className={`n-dot is-${tone}`} />{label}</span>
            <button type="button" className="n-btn is-sm is-ghost" onClick={reload} aria-label="Refresh"><Renew size={16} /></button>
          </span>
        </div>
        <p className="ws-result-text">{s.why}</p>
        <dl className="ws-facts">
          <div><dt>Console</dt><dd>{s.console.host ? `${s.console.host}:${s.console.port}` : "address not set"}{d.machine_name ? ` · ${d.machine_name}` : ""}</dd></div>
          <div><dt>Mode</dt><dd>{d.dev_mode ? "Developer Mode (Device Portal answered)" : s.state === "online" ? "Developer Mode" : "unknown until the relay reaches the Device Portal"}</dd></div>
          <div><dt>OS</dt><dd>{d.os_version || "—"}</dd></div>
          <div><dt>Last check</dt><dd>{d.checked_at ? dateTime(d.checked_at) : "—"}</dd></div>
          <div><dt>Waiting jobs</dt><dd>{s.queue}</dd></div>
        </dl>
        <div className="ws-quick">
          <button type="button" className="n-btn is-sm" disabled={!!busy || !s.console.host || !s.relays.length} onClick={() => run("diag", () => api.xboxDiagnose())}>
            Run diagnosis on the relay
          </button>
        </div>
        <p className="ag-hint">Retail Mode or a console that is off looks the same from outside: the Device Portal does not answer. NOVA never switches console modes; open Dev Home on the console when Developer Mode is needed.</p>
      </section>

      <section className="n-panel ws-card" aria-label="Console address">
        <div className="nova-sectiontitle"><h2>Console address</h2></div>
        <p className="n-sub">Shown on the console in Dev Home → Remote Access. Home networks can change it (DHCP); the relay checks the console's name before every deployment.</p>
        <form className="xb-form" onSubmit={(e) => { e.preventDefault(); run("console", () => api.xboxConsole({ host, port: Number(port) || 11443, pin_sha256: pin })); }}>
          <label>Local address<input className="n-control" id="xbox-host" value={host} onChange={(e) => setHost(e.target.value)} placeholder="192.168.1.134" inputMode="decimal" autoComplete="off" /></label>
          <label>Port<input className="n-control" value={port} onChange={(e) => setPort(e.target.value)} inputMode="numeric" /></label>
          <label className="xb-wide">Device Portal certificate SHA-256 (optional; the relay records it when it pairs)<input className="n-control" value={pin} onChange={(e) => setPin(e.target.value)} placeholder="64 hex characters" autoComplete="off" /></label>
          <button type="submit" className="n-btn is-primary" disabled={!!busy || !host.trim()}>Save address</button>
        </form>
        <p className="ag-hint">Device Portal username and password are never entered here: you type them only on the relay PC.</p>
      </section>

      <section className="n-panel ws-card" aria-label="Home relay">
        <div className="nova-sectiontitle"><h2>Home relay</h2></div>
        <p className="n-sub">A small program on a Windows PC in your home: it connects out to NOVA and talks to the console on your network. No port is opened.</p>
        <ol className="xb-steps">
          <li><a className="n-btn is-sm" href={`${API_BASE}xbox/relay-kit.zip`} download><Download size={16} /> Download the relay</a> and unzip it on the PC.</li>
          <li>
            <button type="button" className="n-btn is-sm" disabled={!!busy} onClick={() => run("pair", async () => setCode(await api.xboxPairing()))}>Pair a relay</button>
            {code ? <span className="xb-code" data-testid="xbox-pairing-code"> Code <b>{code.code}</b> · valid until {dateTime(code.expires)}, one use</span> : null}
          </li>
          <li>On the PC run <code>xbox-relay.ps1</code> and enter NOVA's address, the code and the Device Portal login.</li>
        </ol>
        {s.relays.length ? (
          <ul className="n-list">
            {s.relays.map((r) => (
              <li key={r.id} className="n-row">
                <span className="n-row-main">
                  <strong><span className={`n-dot is-${r.online ? "ok" : "warn"}`} /> {r.name}</strong>
                  <small>{r.online ? "online" : "offline"} · last seen {r.last_seen ? timeAgo(r.last_seen) : "never"}{r.info?.platform ? ` · ${r.info.platform}` : ""}{r.info?.version ? ` · relay ${r.info.version}` : ""}</small>
                </span>
                <button type="button" className="n-btn is-sm" disabled={!!busy} onClick={() => run("revoke", () => api.xboxRevoke(r.id))}>Revoke</button>
              </li>
            ))}
          </ul>
        ) : <p className="n-empty-line">No relay paired yet.</p>}
      </section>

      <section className="n-panel ws-card" aria-label="Signing certificate">
        <div className="nova-sectiontitle"><h2>Signing certificate</h2></div>
        <p className="n-sub">Sideloaded packages must be signed. NOVA keeps its own development certificate on the server (the private key never leaves it); the relay asks the console to trust it once, before the first deployment.</p>
        {s.certificate ? (
          <dl className="ws-facts">
            <div><dt>Subject</dt><dd>{s.certificate.subject}</dd></div>
            <div><dt>Thumbprint</dt><dd className="n-mono">{s.certificate.thumbprint}</dd></div>
            <div><dt>Valid until</dt><dd>{s.certificate.not_after ? dateTime(s.certificate.not_after) : "—"}{s.certificate.expired ? " · expired" : ""}</dd></div>
          </dl>
        ) : <p className="n-empty-line">Created automatically with the first Xbox build.</p>}
        <div className="ws-quick">
          {s.certificate ? <a className="n-btn is-sm" href={`${API_BASE}xbox/certificate.cer`} download><Download size={16} /> Download certificate (.cer)</a>
            : <button type="button" className="n-btn is-sm" disabled={!!busy} onClick={() => run("cert", () => api.xboxCertificate())}>Create now</button>}
        </div>
      </section>

      {s.builds?.length ? (
        <section className="n-panel ws-card" aria-label="Recent Xbox builds">
          <div className="nova-sectiontitle"><h2>Recent builds</h2></div>
          <ul className="n-list">
            {s.builds.slice(0, 8).map((b) => (
              <li key={b.id}>
                <a className="n-row" href={`#/agent/${b.task_id}`}>
                  <span className="n-row-main"><strong>{b.name || b.identity} {b.version}</strong><small>build #{b.id} · {dateTime(b.created)}</small></span>
                </a>
                <XboxStages stages={b.stages} />
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </>
  );
}
