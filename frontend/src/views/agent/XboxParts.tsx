import { useState } from "react";
import { InlineNotification } from "@carbon/react";
import { Camera, CheckmarkOutline, Download, GameConsole, Play, Renew, Rocket, Stop } from "@carbon/icons-react";
import { api } from "../../api/client";
import type { XboxBuild, XboxStage, XboxStatus } from "../../api/types";
import { useAsync } from "../../hooks";
import { navigate } from "../../router";
import { dateTime, errorMessage, timeAgo } from "../../utils";

const TONE: Record<string, string> = { done: "ok", failed: "bad", pending: "warn", unknown: "muted" };
const WORD: Record<string, string> = { done: "done", failed: "failed", pending: "waiting", unknown: "not yet" };

export const CONSOLE_STATE: Record<XboxStatus["state"], [string, string]> = {
  online: ["ok", "Console reachable"],
  no_relay: ["muted", "No home relay"],
  relay_offline: ["warn", "Relay offline"],
  unreachable: ["warn", "Console unreachable"],
  awaiting_auth: ["warn", "Waiting for Device Portal login"],
  certificate_changed: ["bad", "Console certificate changed"],
  wrong_device: ["bad", "Different device at that address"],
};

/** The eight delivery stages, each with its own evidence; never inferred from one another. */
export function XboxStages({ stages }: { stages: XboxStage[] }) {
  return (
    <ol className="xb-stages" aria-label="Delivery stages">
      {stages.map((s) => (
        <li key={s.key} className={`xb-stage is-${s.status}`} title={s.detail || undefined}>
          <span className={`n-dot is-${TONE[s.status] || "muted"}`} />
          <span className="xb-stage-main">
            <b>{s.label}</b>
            <small>{WORD[s.status] || s.status}{s.by === "owner" ? " · by you" : ""}{s.at ? ` · ${timeAgo(s.at)}` : ""}</small>
            {s.detail && s.status !== "unknown" ? <small className="xb-stage-detail">{s.detail}</small> : null}
          </span>
        </li>
      ))}
    </ol>
  );
}

const stage = (b: XboxBuild, key: string) => b.stages.find((s) => s.key === key)?.status ?? "unknown";

/** Xbox card in a request's Overview: build, deploy, launch, evidence, and the owner's own confirmation. */
export function XboxCard({ taskId, running }: { taskId: number; running: boolean }) {
  const st = useAsync(() => api.xboxTask(taskId), [taskId]);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const data = st.data;
  const b = data?.builds?.[0];
  const consoleState = data?.status?.state;
  const act = async (name: string, fn: () => Promise<unknown>) => {
    if (busy) return;
    setBusy(name);
    setError("");
    try {
      await fn();
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy("");
      st.reload();
    }
  };
  const ready = b ? stage(b, "ready") === "done" : false;
  const deployed = b ? stage(b, "deployed") === "done" : false;
  const launched = b ? stage(b, "launched") === "done" : false;
  const pendingJob = b?.jobs.find((j) => j.status === "queued" || j.status === "claimed");
  const noConsole = !data?.status?.console?.host;
  const why = noConsole ? "Set the console address in Settings → Xbox console first." :
    consoleState && consoleState !== "online" ? data?.status?.why : "";
  const lastShot = b?.jobs.find((j) => j.screenshot);
  return (
    <section className="n-panel ws-card xb-card" data-testid="xbox-card" aria-label="Xbox">
      <div className="nova-sectiontitle">
        <h2>Xbox</h2>
        <span>
          {consoleState ? <span className="n-chip"><span className={`n-dot is-${CONSOLE_STATE[consoleState][0]}`} />{CONSOLE_STATE[consoleState][1]}</span> : null}
          <button type="button" className="n-btn is-sm is-ghost" onClick={() => st.reload()} aria-label="Refresh Xbox status"><Renew size={16} /></button>
        </span>
      </div>
      {error ? <InlineNotification kind="error" lowContrast title="Xbox action failed" subtitle={error} hideCloseButton /> : null}
      {b ? (
        <>
          <p className="xb-build-line">
            <b>{b.name || b.identity}</b> {b.version} · build #{b.id} · {dateTime(b.created)}
            {b.facts?.tests?.total ? ` · gameplay tests ${b.facts.tests.passed}/${b.facts.tests.total}` : ""}
          </p>
          <XboxStages stages={b.stages} />
        </>
      ) : (
        <p className="n-empty-line">{running ? "NOVA builds the game natively after the agent's run." : "No Xbox build yet."}</p>
      )}
      <div className="ws-quick xb-actions">
        <button type="button" className="n-btn is-sm" disabled={running || !!busy} onClick={() => act("build", () => api.xboxBuild(taskId))}>
          <Renew size={16} /> {busy === "build" ? "Building…" : "Build for Xbox"}
        </button>
        <button type="button" className="n-btn is-sm" disabled={running || !!busy || noConsole} title={noConsole ? why : undefined}
          onClick={() => act("bd", () => api.xboxBuild(taskId, true))}>
          <Rocket size={16} /> Build &amp; Deploy
        </button>
        {b && ready ? (
          <>
            <button type="button" className="n-btn is-sm is-primary" disabled={!!busy || noConsole || !!pendingJob} onClick={() => act("deploy", () => api.xboxAction(b.id, "deploy"))}>
              <Rocket size={16} /> Deploy
            </button>
            <button type="button" className="n-btn is-sm" disabled={!!busy || !deployed || !!pendingJob} title={!deployed ? "Deploy this build first" : undefined}
              onClick={() => act("launch", () => api.xboxAction(b.id, "launch"))}>
              <Play size={16} /> Launch
            </button>
            {deployed ? (
              <button type="button" className="n-btn is-sm" disabled={!!busy || !!pendingJob} onClick={() => act("stop", () => api.xboxAction(b.id, "stop"))}>
                <Stop size={16} /> Stop
              </button>
            ) : null}
            {deployed ? (
              <button type="button" className="n-btn is-sm" disabled={!!busy || !!pendingJob} onClick={() => act("shot", () => api.xboxAction(b.id, "screenshot"))}>
                <Camera size={16} /> Screenshot
              </button>
            ) : null}
          </>
        ) : null}
        {b?.web?.available ? (
          <button type="button" className="n-btn is-sm is-primary" onClick={() => navigate(`live/${b.id}`)} data-testid="xbox-play-browser"
            title="The same game exported for the browser: play it on this device, send feedback as a revision">
            <GameConsole size={16} /> Play in browser
          </button>
        ) : null}
        {b?.downloadable ? <a className="n-btn is-sm" href={api.xboxPackageUrl(b.id)} download={b.file}><Download size={16} /> Download package</a> : null}
      </div>
      {why ? <p className="ag-hint">{why}</p> : null}
      {b?.web?.available ? (
        <p className="ag-hint" data-testid="xbox-web-runtime">
          Browser runtime health: {b.web.runtime?.ran
            ? `${b.web.runtime.ok ? "passed" : "failed"} (${b.web.runtime.verdict || "?"}, ${b.web.runtime.errors?.total ?? 0} errors in ${b.web.runtime.seconds ?? "?"} s of NOVA's sustained check in Chromium)`
            : "not verified for this build"}. Browser evidence only, not the console.
        </p>
      ) : null}
      {pendingJob ? <p className="ag-hint">{pendingJob.action} is waiting for the home relay ({pendingJob.status}).</p> : null}
      {lastShot ? (
        <figure className="xb-shot">
          <img src={api.xboxShotUrl(lastShot.id)} alt={`Console screenshot after ${lastShot.action}`} loading="lazy" />
          <figcaption>TV picture taken by the Device Portal after {lastShot.action} · {timeAgo(lastShot.finished)}</figcaption>
        </figure>
      ) : null}
      {b && launched && stage(b, "hardware_verified") !== "done" ? (
        <div className="xb-confirm">
          <p>Only you can confirm the game really plays on the TV (controller, picture, sound). NOVA never marks this itself.</p>
          <input className="n-control" value={note} onChange={(e) => setNote(e.target.value)} placeholder="What you saw (optional)" aria-label="Note about the test on the console" />
          <button type="button" className="n-btn is-sm is-primary" disabled={!!busy} onClick={() => act("hw", () => api.xboxConfirm(b.id, "hardware_verified", true, note))}>
            <CheckmarkOutline size={16} /> It works on my Xbox
          </button>
          <button type="button" className="n-btn is-sm" disabled={!!busy} onClick={() => act("hwno", () => api.xboxConfirm(b.id, "hardware_verified", false, note))}>
            It does not work
          </button>
        </div>
      ) : null}
      {b && stage(b, "hardware_verified") === "done" && stage(b, "owner_accepted") === "unknown" ? (
        <div className="xb-confirm">
          <button type="button" className="n-btn is-sm is-primary" disabled={!!busy} onClick={() => act("acc", () => api.xboxConfirm(b.id, "owner_accepted", true, note))}>
            <CheckmarkOutline size={16} /> Accept this build
          </button>
          <button type="button" className="n-btn is-sm" onClick={() => document.getElementById("task-follow")?.focus()}>Request revision</button>
        </div>
      ) : null}
      {b?.jobs.length ? (
        <details className="ws-details">
          <summary>Deployment history ({b.jobs.length})</summary>
          <ul className="xb-jobs">
            {b.jobs.map((j) => (
              <li key={j.id}>
                <span className={`n-dot is-${j.status === "done" ? "ok" : j.status === "failed" || j.status === "expired" ? "bad" : "warn"}`} />
                <b>{j.action}</b> {j.status} · {timeAgo(j.finished || j.created)}{j.detail ? ` — ${j.detail}` : ""}
                {j.log ? <pre className="n-quiet">{j.log}</pre> : null}
              </li>
            ))}
          </ul>
        </details>
      ) : null}
      <p className="xb-foot">A successful build proves compilation and a valid signed package, not that the game runs on the console.</p>
    </section>
  );
}
