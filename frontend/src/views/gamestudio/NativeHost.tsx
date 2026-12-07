import { useEffect, useState } from "react";
import { useAsync } from "../../hooks";
import { errorMessage, timeAgo } from "../../utils";
import { studioApi, type HostActionName, type HostJob, type StudioProject } from "./api";

/* Native development host: the real Unity Editor on the owner's PC, driven through the home relay (no WebGL build,
   no GitHub Actions run). NOVA only queues fixed actions; the owner watches and edits in the Editor with Moonlight. */

const LABELS: Record<string, string> = {
  unity_checkout: "Get project", unity_open: "Open editor", unity_compile: "Compile", unity_logs: "Errors",
  unity_tests: "Tests", unity_play: "Play", unity_stop: "Stop", unity_screenshot: "Screenshot", unity_try: "Agent change",
  unity_back: "Back to branch", unity_checkpoint: "Checkpoint",
};

export function NativeHost({ project }: { project: StudioProject }) {
  const h = useAsync(() => studioApi.projectHost(project.id), [project.id]);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [task, setTask] = useState("");
  const waiting = (h.data?.jobs ?? []).some((j) => j.status === "queued" || j.status === "claimed");

  useEffect(() => {
    if (!waiting) return;
    const t = window.setInterval(() => h.reload(), 5000);
    return () => window.clearInterval(t);
  }, [waiting, h]);

  const run = async (key: string, f: () => Promise<unknown>) => {
    setBusy(key);
    setError("");
    try {
      await f();
      h.reload();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy("");
    }
  };
  const act = (name: HostActionName) => run(name, () => studioApi.hostAction(project.id, name));

  if (!h.data) return <section className="n-panel gs-host" aria-label="Native editing">{h.error ? <p className="gs-error">{h.error}</p> : <p className="gs-muted">Checking the development host…</p>}</section>;
  const { status, checkout, jobs, metrics } = h.data;
  const ready = status.state === "ready";
  const stream = project.settings.stream;
  const btn = (name: HostActionName, label: string, primary = false, need = true) => (
    <button key={name} className={`n-btn is-sm${primary ? " is-primary" : ""}`} disabled={!!busy || (need && !checkout.present)}
      onClick={() => act(name)} data-testid={`gs-host-${name}`}>{busy === name ? "…" : label}</button>
  );

  return (
    <section className="n-panel gs-host" aria-label="Native editing" data-testid="gs-host">
      <div className="gs-row gs-wrap gs-host-head">
        <strong>Native Unity editing</strong>
        <span className={`n-chip${ready ? " is-ok" : ""}`} data-testid="gs-host-state">{ready ? `PC ready · ${status.host?.relay}` : "unavailable"}</span>
        {ready && checkout.editor ? <span className="gs-muted">Editor: {checkout.editor}</span> : null}
      </div>
      {!ready ? (
        <div>
          <p className="gs-muted" data-testid="gs-host-reason">Interactive native editing is not available: {status.reason} No remote Unity Editor exists until your PC is set up; the browser export below stays optional.</p>
          {!status.authorized ? (
            <button className="n-btn is-sm" onClick={() => run("auth", () => studioApi.authorizeHost(true))} disabled={!!busy} data-testid="gs-host-authorize">
              Allow NOVA to use my PC as the Unity development host
            </button>
          ) : null}
        </div>
      ) : (
        <>
          <div className="gs-row gs-wrap">
            {btn("get", checkout.present ? "Update project" : "Get project", !checkout.present, false)}
            {btn("checkpoint", "Save my Unity edits")}
          </div>
          <details className="gs-host-more">
          <summary className="gs-muted">More Unity tools</summary>
          <div className="gs-row gs-wrap">
            {btn("open", "Open Unity (no play)")}
            {btn("compile", "Compile")}
            {btn("logs", "View errors")}
            {btn("tests", "Run tests")}
            {btn("screenshot", "Screenshot")}
            {btn("back", "Back to branch")}
          </div>
          <p className="gs-muted">
            {stream?.host ? <>Watch and edit in the Unity Editor with Moonlight: PC <strong>{stream.host}</strong>, app <strong>{stream.app || "Desktop"}</strong>. </> :
              <>Set your PC's address in Settings → Streaming to watch the Editor with Moonlight. </>}
            Edit in Unity itself (scenes, materials, lighting, values), save the scene, then Save my Unity edits: NOVA commits it from your PC and protected parts are refused.
          </p>
          <form className="gs-row gs-wrap" onSubmit={(e) => { e.preventDefault(); const n = Number(task); if (n > 0) void run("try", () => studioApi.hostTry(project.id, n)); }}>
            <input className="n-control gs-task" inputMode="numeric" value={task} onChange={(e) => setTask(e.target.value.replace(/\D/g, ""))} placeholder="Agent task #" aria-label="Agent task number" />
            <button className="n-btn is-sm" disabled={!!busy || !task || !checkout.present} data-testid="gs-host-try">Try this agent change on my PC</button>
          </form>
          </details>
        </>
      )}
      {error ? <p className="gs-error" role="alert">{error}</p> : null}
      {jobs.length ? (
        <ul className="gs-list gs-host-jobs" data-testid="gs-host-jobs">
          {jobs.slice(0, 8).map((j) => <JobRow key={j.id} job={j} project={project} onSent={() => h.reload()} />)}
        </ul>
      ) : null}
      {metrics.open.length || metrics.compile.length || metrics.try.length ? (
        <p className="gs-muted" data-testid="gs-host-metrics">
          Measured on your PC: {metrics.open[0] ? `open ${Math.round(metrics.open[0].seconds)} s (${metrics.open[0].cache ?? "?"} cache)` : ""}
          {metrics.compile[0] ? ` · compile ${metrics.compile[0].seconds.toFixed(1)} s` : ""}
          {metrics.try[0] ? ` · agent change to compiled ${metrics.try[0].seconds.toFixed(1)} s` : ""}
          {` · ${metrics.ci_runs_avoided} GitHub run(s) avoided`}
        </p>
      ) : null}
    </section>
  );
}

function JobRow({ job, project, onSent }: { job: HostJob; project: StudioProject; onSent: () => void }) {
  const [sent, setSent] = useState("");
  const errors = (job.unity?.messages ?? []).filter((m) => m.severity === "error");
  return (
    <li>
      <strong>{LABELS[job.action] ?? job.action}</strong> · {job.status === "queued" ? "waiting for the PC" : job.status === "claimed" ? "running on the PC" : job.ok ? "ok" : "failed"}
      <small className="gs-muted"> {timeAgo(job.created)}</small>
      {job.detail ? <div className="gs-muted">{job.detail}</div> : null}
      {errors.length ? (
        <ul className="gs-diag">{errors.slice(0, 8).map((m, i) => <li key={i}><code>{m.file}{m.line ? `:${m.line}` : ""}</code> {m.message}</li>)}</ul>
      ) : null}
      {job.unity?.protected?.length ? <div className="gs-error">Protected: {job.unity.protected.slice(0, 5).join(", ")}</div> : null}
      {job.log ? <pre className="gs-log">{job.log.slice(-1500)}</pre> : null}
      {job.screenshot ? <img className="gs-shot" src={`/autopilot/api/xbox/jobs/${job.id}/screenshot`} alt="Unity Game view on your PC" /> : null}
      {job.action === "unity_try" && errors.length && job.params?.task_id ? (
        <button className="n-btn is-ghost is-sm" disabled={!!sent} onClick={async () => {
          try { const r = await studioApi.hostSend(project.id, job.id); setSent(`Sent ${r.sent} error(s) to task ${r.task_id}.`); onSent(); }
          catch (e) { setSent(errorMessage(e)); }
        }}>Send these errors to the agent (task {job.params.task_id})</button>
      ) : null}
      {sent ? <div className="gs-muted">{sent}</div> : null}
    </li>
  );
}
