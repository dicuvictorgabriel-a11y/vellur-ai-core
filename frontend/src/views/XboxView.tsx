import { useEffect, useState } from "react";
import { InlineNotification } from "@carbon/react";
import { Download, Renew } from "@carbon/icons-react";
import { API_BASE, api } from "../api/client";
import type { EngineLevel, EngineRegistry, UnityLicenceStatus, XboxJob, XboxStatus } from "../api/types";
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
      <UnityLicence />
      <Engines />
    </div>
  );
}

/** The console's Device Portal certificate changed (normal after it restarts into Developer Mode): the owner approves the
 *  new one here; the relay pins it only if the console still shows exactly this fingerprint and the same console answers. */
function TrustCertificate({ trust, busy, run, reload }: {
  trust: NonNullable<XboxStatus["certificate_trust"]>;
  busy: string;
  run: (name: string, fn: () => Promise<unknown>) => Promise<void>;
  reload: () => void;
}) {
  const fp = trust.fingerprint;
  const approve = () => run("trust", async () => {
    await api.xboxTrustCertificate(fp);
    window.setTimeout(reload, 15000);   // the relay picks the job up within ~10 s
  });
  return (
    <div className="xb-trust" data-testid="xbox-trust">
      <p className="n-sub">
        This is normal right after the console restarts into Developer Mode or after Remote Access changes in Dev Home.
        Approve it only if you just did that. The relay checks that the same console answers.
      </p>
      {fp ? <p className="xb-fingerprint"><span>New certificate SHA-256</span><code>{fp.match(/.{1,8}/g)?.join(" ")}</code></p> : null}
      {trust.possible ? (
        <button type="button" className="n-btn is-primary" id="xbox-trust-certificate" disabled={!!busy} onClick={approve}>
          {busy === "trust" ? "Sending to the relay…" : "Trust the new certificate"}
        </button>
      ) : <p className="ag-hint">{trust.reason}</p>}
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
        {s.certificate_trust ? <TrustCertificate trust={s.certificate_trust} busy={busy} run={run} reload={reload} /> : null}
        <div className="ws-quick">
          <button type="button" className="n-btn is-sm" disabled={!!busy || !s.console.host || !s.relays.length} onClick={() => run("diag", () => api.xboxDiagnose())}>
            Run diagnosis on the relay
          </button>
          <button type="button" className="n-btn is-sm" disabled={!!busy || !s.console.host || !s.relays.length} onClick={() => run("probe", () => api.xboxProbe())}
            data-testid="xbox-probe">
            Measure console capabilities
          </button>
        </div>
        {s.probe ? <ProbeResult job={s.probe} /> : null}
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

/** Unity games (docs/UNITY.md) are built by the game repository's GitHub Actions with the owner's own Unity Personal
 *  licence. Saved write-only: the server only ever answers "saved" and a masked e-mail, then sets the repository secrets. */
function UnityLicence() {
  const st = useAsync(() => api.xboxUnity(), []);
  const [licence, setLicence] = useState("");
  const [fileName, setFileName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const u: UnityLicenceStatus | null = st.data;
  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setError("");
    try {
      await fn();
      setLicence(""); setFileName(""); setPassword("");
      st.reload();
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy(false);
    }
  };
  const pick = async (file: File | undefined) => {
    if (!file) return;
    setFileName(file.name);
    setLicence(await file.text());
  };
  const repos = u ? Object.keys(u.secrets) : [];
  return (
    <section className="n-panel ws-card" aria-label="Unity licence" data-testid="xbox-unity">
      <div className="nova-sectiontitle">
        <h2>Unity licence</h2>
        {u ? <span className="n-chip"><span className={`n-dot is-${u.saved ? "ok" : "warn"}`} />{u.saved ? `saved · ${u.email}` : "not saved"}</span> : null}
      </div>
      <p className="n-sub">Unity games are compiled, tested and packaged by GitHub Actions in the game's repository, with your free Unity Personal licence. NOVA never accepts Unity's terms for you: get the licence once in Unity Hub (Preferences → Licenses → Add), then choose the file here. On Windows it is <span className="n-mono">C:\ProgramData\Unity\Unity_lic.ulf</span>.</p>
      {st.error ? <LoadError message={st.error} onRetry={st.reload} /> : null}
      {error ? <InlineNotification kind="error" lowContrast title="Not saved" subtitle={error} hideCloseButton /> : null}
      <form className="xb-form" onSubmit={(e) => { e.preventDefault(); act(() => api.xboxUnitySave({ licence, email, password })); }}>
        <label className="xb-wide">Licence file (Unity_lic.ulf)<input className="n-control" id="unity-licence" type="file" accept=".ulf,.xml,text/xml" onChange={(e) => pick(e.target.files?.[0])} /></label>
        <label>Unity account e-mail<input className="n-control" id="unity-email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="off" /></label>
        <label>Unity account password<input className="n-control" id="unity-password" type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" /></label>
        <button type="submit" className="n-btn is-primary" disabled={busy || !licence || !email.trim() || !password}>{u?.saved ? "Replace licence" : "Save licence"}</button>
      </form>
      {fileName ? <p className="ag-hint">Chosen: {fileName}</p> : null}
      <p className="ag-hint">Stored write-only on your server, like the GitHub token. NOVA puts it into the repository's Actions secrets (UNITY_LICENSE, UNITY_EMAIL, UNITY_PASSWORD); the GitHub token needs the Secrets and Workflows permissions. You can also add those three secrets on GitHub yourself instead.</p>
      {u ? <p className="xb-foot">Builds during verification: {u.ci ? `on, up to ${u.minutes} min per run` : "off"}{repos.length ? ` · secrets set on ${repos.join(", ")}` : ""}{u.updated ? ` · saved ${timeAgo(u.updated)}` : ""}</p> : null}
      {u?.saved ? <div className="ws-quick"><button type="button" className="n-btn is-sm" disabled={busy} onClick={() => act(() => api.xboxUnityForget())}>Remove from NOVA</button></div> : null}
    </section>
  );
}

const LEVEL: Record<EngineLevel, [string, string]> = {
  hardware_verified: ["ok", "On your Xbox"],
  build_verified: ["accent", "Proven by NOVA's build"],
  implemented: ["warn", "Implemented, no automatic check"],
  engine_feature: ["muted", "Engine feature, not used yet"],
  unavailable: ["muted", "Not available"],
};

const label = (key: string) => key.replace(/_/g, " ");

/** Game Engine Registry (app/engines.py): engines NOVA can build, capability evidence and live build evidence. */
function Engines() {
  const st = useAsync(() => api.xboxEngines(), []);
  const r: EngineRegistry | null = st.data;
  if (st.error) return <LoadError message={st.error} onRetry={st.reload} />;
  if (!r) return null;
  return (
    <section className="n-panel ws-card" aria-label="Game engines" data-testid="xbox-engines">
      <div className="nova-sectiontitle"><h2>Game engines</h2></div>
      <p className="n-sub">What NOVA can build for your Xbox, and how far each part is proven. Only your confirmation of a launched game counts as “On your Xbox”.</p>
      {r.engines.map((e) => (
        <details key={e.id} className="xb-engine" open={e.id === "godot3"}>
          <summary>
            <strong>{e.name}</strong> <span className="n-chip">{e.licence}</span>
            <span className="n-chip"><span className={`n-dot is-${e.hardware_verified ? "ok" : "warn"}`} />{e.hardware_verified ? "confirmed on your Xbox" : "not yet confirmed on your Xbox"}</span>
          </summary>
          <p className="xb-build-line">{e.role} Template: <span className="n-mono">{e.template}</span> · app id <span className="n-mono">{e.package.application_id}</span>{e.package.framework_dependency ? <> · needs <span className="n-mono">{e.package.framework_dependency}</span></> : null}</p>
          <p className="xb-foot">Builds {e.evidence.builds} · packaged {e.evidence.packaged} · launched {e.evidence.launched} · confirmed {e.evidence.hardware_verified}{e.evidence.toolchain?.engine ? ` · last engine ${e.evidence.toolchain.engine}` : ""}</p>
          <ul className="xb-caps">
            {Object.entries(e.capabilities).map(([k, c]) => (
              <li key={k} className={`xb-cap is-${c.status}`} title={c.how}>
                <span className={`n-dot is-${LEVEL[c.status][0]}`} />
                <span className="xb-stage-main"><b>{label(k)}</b><small>{LEVEL[c.status][1]}</small></span>
              </li>
            ))}
          </ul>
          {e.risks.length ? <ul className="xb-risks">{e.risks.map((x) => <li key={x}>{x}</li>)}</ul> : null}
        </details>
      ))}
      <details className="xb-engine">
        <summary><strong>Evaluated and not used</strong></summary>
        <ul className="xb-risks">{r.evaluated.map((x) => <li key={x.id}><b>{x.name}</b> ({x.licence}): {x.verdict}. {x.reason}.</li>)}</ul>
      </details>
    </section>
  );
}

/** What the console answered to the read-only probe (Live Game Studio, Xbox-first investigation). Measured facts only. */
function ProbeResult({ job }: { job: XboxJob }) {
  const p = job.probe;
  return (
    <details className="ws-details" data-testid="xbox-probe-result" open={!!p}>
      <summary>Capability probe · {job.status}{job.finished ? ` · ${dateTime(job.finished)}` : ""}{job.detail ? ` — ${job.detail}` : ""}</summary>
      {p ? (
        <>
          <p className="ag-hint">Device Portal screenshots: {p.screenshot_fps ? `${p.screenshot_fps} per second` : "none succeeded"} (still pictures, not a video
            stream). Every request was a read (GET); nothing was changed on the console.</p>
          <ul className="xb-jobs">
            {p.endpoints.map((e) => (
              <li key={e.path}>
                <span className={`n-dot is-${e.ok ? "ok" : "bad"}`} /> <code>{e.path}</code> {e.status ?? "no answer"} · {e.ms} ms
                {e.facts ? ` · ${Object.entries(e.facts).map(([k, v]) => `${k}: ${String(v)}`).join(", ")}` : ""}{e.error ? ` — ${e.error}` : ""}
              </li>
            ))}
          </ul>
        </>
      ) : <p className="ag-hint">{job.status === "failed" ? "The probe did not run." : "Waiting for the home relay (version 1.2.0 or newer)."}</p>}
    </details>
  );
}
