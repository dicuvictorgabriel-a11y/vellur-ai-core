import { useEffect, useMemo, useState, type MouseEvent } from "react";
import { useAsync } from "../../hooks";
import { errorMessage, timeAgo } from "../../utils";
import { captureUrl, shotUrl, studioApi, videoUrl, type DirectorSettings, type LiveEntry, type StudioProject, type TimelineEntry, type View } from "./api";

/* Live Director: supervise the agent's game from a phone. Real captures of the Unity Game and Scene views from the
   Editor on the owner's PC (no remote desktop), a timeline with before/after, notes pinned on a capture that go to the
   agent, Play/Stop/Capture/Record. Everything goes through the native development host (app/director.py). */

type Pin = { x: number; y: number };

export function Director({ project }: { project: StudioProject }) {
  const d = useAsync(() => studioApi.director(project.id), [project.id]);
  const [view, setView] = useState<View>("game");
  const [sel, setSel] = useState<number | null>(null);
  const [compare, setCompare] = useState(false);
  const [split, setSplit] = useState(50);
  const [pin, setPin] = useState<Pin | null>(null);
  const [text, setText] = useState("");
  const [task, setTask] = useState<number | "">("");
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);

  const timeline = d.data?.timeline ?? [];
  const control = d.data?.control ?? null;
  const controlBusy = !!control && (control.status === "queued" || control.status === "claimed");
  const waiting = controlBusy || timeline.some((e) => e.status === "queued" || e.status === "claimed");
  useEffect(() => {
    const t = window.setInterval(() => { if (document.visibilityState === "visible") d.reload(); }, waiting ? 5000 : 20000);
    return () => window.clearInterval(t);
  }, [waiting, d]);

  const shots = useMemo(() => timeline.filter((e) => e.captures.length || e.video), [timeline]);
  const current = shots.find((e) => e.job === sel) ?? shots[0];
  const shown: View = current && !current.captures.includes(view) ? current.captures[0] ?? "game" : view;
  const before = current ? shots.find((e) => e.job < current.job && e.captures.includes(shown)) : undefined;
  const tasks = d.data?.tasks ?? [];
  const target = task || tasks.find((t) => t.running)?.id || tasks[0]?.id;

  const run = async (key: string, f: () => Promise<unknown>, ok?: string) => {
    setBusy(key);
    setMsg(null);
    try {
      await f();
      if (ok) setMsg({ tone: "ok", text: ok });
      d.reload();
    } catch (e) {
      setMsg({ tone: "bad", text: errorMessage(e) });
    } finally {
      setBusy("");
    }
  };
  const save = (data: Partial<DirectorSettings>) => run("settings", () => studioApi.directorSettings(project.id, data));

  if (!d.data) return <section className="n-panel gs-dir" aria-label="Live Director">{d.error ? <p className="gs-error">{d.error}</p> : <p className="gs-muted">Loading Live Director…</p>}</section>;
  const { host, settings, scenes, notes } = d.data;
  const ready = host.state === "ready" && !!d.data.checkout.present;
  const playing = ready && !!d.data.checkout.playing;
  const linked = playing && !!d.data.checkout.link;
  const live = d.data.live ?? [];
  const unityOpen = ready && !!d.data.checkout.editor && !["NotRunning", "ServerUnavailable", "Unreachable"].includes(d.data.checkout.editor);
  const doing = controlBusy ? (control?.action === "unity_close" ? "Closing Unity on your laptop…" : control?.action === "unity_stop" ? "Stopping the game…"
    : "Starting the game on your laptop… (the first time Unity needs a minute or two to open)") : "";
  const state = doing || (!ready ? "Laptop not ready" : playing ? "▶ The game is running on your laptop" : unityOpen ? "Unity is open, the game is stopped" : "Unity is closed");

  const onPin = (e: MouseEvent<HTMLDivElement>) => {
    if (compare || !current?.captures.length) return;
    const r = e.currentTarget.getBoundingClientRect();
    setPin({ x: Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), y: Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)) });
  };
  const changeNow = () => {
    void run("live", async () => {
      const r = await studioApi.directorLive(project.id, text.trim());
      const ok = r.changes.filter((c) => c.ok).length;
      setMsg({ tone: ok ? "ok" : "bad", text: ok ? `${r.say || "Changed"} (${ok} value${ok > 1 ? "s" : ""})` : r.say || "Nothing to change live: send it to the agent." });
      if (ok) setText("");
    });
  };
  const send = () => {
    const body = { text: text.trim(), task_id: target || undefined, ...(current?.captures.length ? { job_id: current.job, view: shown } : {}),
      ...(pin ? { x: pin.x, y: pin.y } : {}) };
    void run("note", async () => {
      const r = await studioApi.directorNote(project.id, body);
      setText("");
      setPin(null);
      setMsg({ tone: "ok", text: r.sent ? `Sent to the agent (task ${r.note.task_id}).` :
        `Waiting for the agent: task ${r.note.task_id} reads it while it works, or gets it when this run ends.` });
    });
  };

  return (
    <section className="n-panel gs-dir" aria-label="Live Director" data-testid="gs-director">
      <div className="gs-play" data-testid="gs-play">
        <div className={`gs-play-state${playing ? " is-on" : ""}`} data-testid="gs-play-state" role="status">{state}</div>
        <div className="gs-play-buttons">
          {playing ? (
            <button className="n-btn gs-play-big" disabled={!ready || !!busy || controlBusy} data-testid="gs-play-stop"
              onClick={() => run("stop", () => studioApi.hostAction(project.id, "stop"))}>■ Stop game</button>
          ) : (
            <button className="n-btn is-primary gs-play-big" disabled={!ready || !!busy || controlBusy} data-testid="gs-play-start"
              onClick={() => run("start", () => studioApi.directorStart(project.id))}>▶ Start game</button>
          )}
          <button className="n-btn gs-play-big" disabled={!ready || !!busy || controlBusy || !unityOpen} data-testid="gs-play-close"
            onClick={() => run("close", () => studioApi.directorClose(project.id))}>⏻ Close Unity</button>
        </div>
        <label className="gs-row gs-muted"><input type="checkbox" checked={settings.fill} onChange={(e) => save({ fill: e.target.checked })} data-testid="gs-play-fill" /> Fill the screen (for the TV)</label>
        {control && control.status === "done" && control.ok === false ? <p className="gs-error" data-testid="gs-play-error">{control.detail}</p> : null}
      </div>
      <div className="gs-row gs-wrap gs-dir-head">
        <strong>Live Director</strong>
        <span className={`n-chip${ready ? " is-ok" : ""}`} data-testid="gs-dir-state">{ready ? "watching your PC" : "PC not ready"}</span>
        {settings.auto ? <span className="n-chip" data-testid="gs-dir-auto">automatic after each agent run</span> : null}
        {playing ? <span className="n-chip is-ok" data-testid="gs-dir-playing">▶ you are playing</span> : null}
      </div>
      {playing ? (
        <p className="gs-muted" data-testid="gs-dir-playing-note">
          {linked ? "Say what to change and press ⚡ Change it now: values change in the running game within seconds. Agent changes wait until you stop."
            : "You are playing. Live values need the NOVA kit in this project; agent changes wait until you stop."}
        </p>
      ) : null}
      {!ready ? <p className="gs-muted" data-testid="gs-dir-reason">{host.state === "ready" ? "Use Get project below first." : host.reason}</p> : null}

      <div className="gs-dir-stage">
        <div className="n-seg gs-dir-views" role="tablist" aria-label="Unity view">
          {(["game", "scene"] as View[]).map((v) => (
            <button key={v} role="tab" aria-selected={shown === v} className={shown === v ? "is-on" : ""} disabled={!!current && !current.captures.includes(v)}
              onClick={() => setView(v)} data-testid={`gs-dir-view-${v}`}>{v === "game" ? "Game" : "Scene"}</button>
          ))}
          <button aria-pressed={compare} className={compare ? "is-on" : ""} disabled={!before} onClick={() => setCompare(!compare)} data-testid="gs-dir-compare">Before / after</button>
        </div>
        {current?.captures.length ? (
          <div className={`gs-dir-frame${compare ? " is-compare" : ""}`} onClick={onPin} data-testid="gs-dir-frame">
            <img src={captureUrl(current.job, shown)} alt={`${shown === "game" ? "Game" : "Scene"} view from your PC: ${current.label}`} draggable={false} />
            {compare && before ? (
              <img className="gs-dir-before" src={captureUrl(before.job, shown)} alt={`Before: ${before.label}`} style={{ clipPath: `inset(0 ${100 - split}% 0 0)` }} draggable={false} data-testid="gs-dir-before" />
            ) : null}
            {compare ? <span className="gs-dir-split" style={{ left: `${split}%` }} aria-hidden /> : null}
            {pin && !compare ? <span className="gs-dir-pin" style={{ left: `${pin.x * 100}%`, top: `${pin.y * 100}%` }} data-testid="gs-dir-pin" aria-hidden /> : null}
          </div>
        ) : current?.video ? null : (
          <div className="gs-dir-empty" data-testid="gs-dir-empty">No capture yet. Press Capture to see the game as it really looks in Unity on your PC.</div>
        )}
        {compare && before ? (
          <label className="gs-dir-range">
            <span className="gs-muted">Before · task {before.task_id ?? "–"} · {timeAgo(before.created)}</span>
            <input type="range" min={0} max={100} value={split} onChange={(e) => setSplit(Number(e.target.value))} aria-label="Before / after divider" />
            <span className="gs-muted">After</span>
          </label>
        ) : null}
        {current?.video ? <video className="gs-dir-video" src={videoUrl(current.job)} controls playsInline muted data-testid="gs-dir-video" /> : null}
        {current ? <p className="gs-muted gs-dir-caption">{current.label} · {timeAgo(current.created)}{current.errors ? ` · ${current.errors} compile error(s)` : ""}</p> : null}
      </div>

      <div className="gs-dir-controls">
        <button className="n-btn is-primary" disabled={!ready || !!busy} onClick={() => run("capture", () => studioApi.directorCapture(project.id, true), "Capture requested: Unity plays the scene for a few seconds")} data-testid="gs-dir-capture">◉ Capture</button>
        <button className="n-btn" disabled={!ready || !!busy} onClick={() => run("record", () => studioApi.directorRecord(project.id), `Recording ${settings.record_seconds} s of Play Mode`)} data-testid="gs-dir-record">⏺ Record {settings.record_seconds} s</button>
      </div>

      <div className="gs-dir-note">
        <textarea className="n-control" rows={2} value={text} onChange={(e) => setText(e.target.value)} placeholder={pin ? "What should change here?" : "Tap the picture to point at something, then tell the agent what to change"} aria-label="Note to the agent" data-testid="gs-dir-text" />
        <div className="gs-row gs-wrap">
          {tasks.length > 1 ? (
            <select className="n-control" value={target ?? ""} onChange={(e) => setTask(Number(e.target.value) || "")} aria-label="Agent task">
              {tasks.map((t) => <option key={t.id} value={t.id}>Task {t.id}{t.running ? " (working)" : ""}: {t.title.slice(0, 40)}</option>)}
            </select>
          ) : null}
          {pin ? <button className="n-btn is-ghost is-sm" onClick={() => setPin(null)}>Clear point</button> : null}
          {linked ? <button className="n-btn is-primary is-sm" disabled={!text.trim() || !!busy} onClick={changeNow} data-testid="gs-dir-live">{busy === "live" ? "Changing…" : "⚡ Change it now"}</button> : null}
          <button className={`n-btn is-sm${linked ? "" : " is-primary"}`} disabled={!text.trim() || !target || !!busy} onClick={send} data-testid="gs-dir-send">
            {target ? `Send to the agent (task ${target})` : "No agent task yet"}
          </button>
        </div>
      </div>
      {msg ? <p className={msg.tone === "ok" ? "gs-muted" : "gs-error"} role="status">{msg.text}</p> : null}

      {live.length ? (
        <ul className="gs-list gs-dir-live" aria-label="Live changes" data-testid="gs-dir-livelog">
          {live.slice(0, 5).map((e, i) => <LiveRow key={e.at} e={e} busy={!!busy}
            keep={() => run("keep", () => studioApi.directorLiveKeep(project.id, i), "Kept: saved as Game Studio edits (press Save to put them on GitHub)")}
            undo={() => run("undo", () => studioApi.directorLiveUndo(project.id, i), "Undone in the running game")} />)}
        </ul>
      ) : null}

      {timeline.length ? (
        <ol className="gs-dir-timeline" aria-label="Visual timeline" data-testid="gs-dir-timeline">
          {timeline.slice(0, 30).map((e) => <Card key={e.job} e={e} on={e.job === current?.job} pick={() => { setSel(e.job); setCompare(false); setPin(null); }} />)}
        </ol>
      ) : null}

      {d.data.playtests?.length ? (
        <ul className="gs-list" aria-label="Playtests in Unity" data-testid="gs-dir-playtests">
          {d.data.playtests.slice(0, 5).map((p) => (
            <li key={p.job}>
              <strong>{p.status === "queued" || p.status === "claimed" ? "⏳" : p.ok ? "✓" : "✗"} {p.by === "verify" ? "NOVA's check" : "Agent playtest"}</strong>
              {p.task_id ? <small className="gs-muted"> · task {p.task_id}</small> : null} <small className="gs-muted">· {timeAgo(p.created)}</small>
              <div className="gs-muted">{p.detail}</div>
              {p.shots.length ? <div className="gs-row gs-wrap">{p.shots.map((n) => (
                <a key={n} href={shotUrl(p.job, n)} target="_blank" rel="noreferrer"><img className="gs-dir-shot" src={shotUrl(p.job, n)} alt={n} loading="lazy" /></a>
              ))}</div> : null}
            </li>
          ))}
        </ul>
      ) : null}

      {notes.length ? (
        <ul className="gs-list" aria-label="Notes to the agent" data-testid="gs-dir-notes">
          {notes.slice(0, 5).map((n) => (
            <li key={n.id}>{n.text.slice(0, 120)} <small className="gs-muted">· task {n.task_id} · {n.status === "pending" ? "waiting" : n.status === "read" ? "read by the agent" : "sent"} · {timeAgo(n.created)}</small></li>
          ))}
        </ul>
      ) : null}

      <details className="gs-dir-settings">
        <summary>Director settings</summary>
        <label className="gs-check"><input type="checkbox" checked={settings.auto} onChange={(e) => save({ auto: e.target.checked })} data-testid="gs-dir-set-auto" />
          After each agent run, try the change on my PC and capture it automatically</label>
        <label className="gs-check"><input type="checkbox" checked={settings.agent} onChange={(e) => save({ agent: e.target.checked })} data-testid="gs-dir-set-agent" />
          Autonomous mode: let the agent compile, play-test and capture the game on my PC while it works (it never interrupts my game)</label>
        <p className="gs-muted">Both run the agent's checked change (protected parts refused) in the Unity host folder on your PC, never anywhere else.</p>
        <label>Playable scene{" "}
          <select className="n-control" value={settings.scene} onChange={(e) => save({ scene: e.target.value })} aria-label="Playable scene" data-testid="gs-dir-scene">
            <option value="">First scene in Build Profiles{scenes[0] ? ` (${scenes[0]})` : ""}</option>
            {scenes.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </label>
        <div className="gs-row gs-wrap">
          <button className="n-btn is-sm" disabled={!ready || !!busy} onClick={() => run("scene", () => studioApi.directorScene(project.id), "Unity reopens on the playable scene")} data-testid="gs-dir-load-scene">Reopen Unity on this scene</button>
          <label>Recording{" "}
            <select className="n-control" value={settings.record_seconds} onChange={(e) => save({ record_seconds: Number(e.target.value) })} aria-label="Recording length">
              {[5, 8, 12, 20].map((s) => <option key={s} value={s}>{s} s</option>)}
            </select>
          </label>
        </div>
      </details>
    </section>
  );
}

function Card({ e, on, pick }: { e: TimelineEntry; on: boolean; pick: () => void }) {
  const state = e.status === "queued" ? "waiting for the PC" : e.status === "claimed" ? "on the PC now" : e.ok ? "" : "failed";
  return (
    <li>
      <button className={`gs-dir-card${on ? " is-on" : ""}`} onClick={pick} aria-pressed={on} title={e.detail}>
        {e.captures.length ? <img src={captureUrl(e.job, e.captures.includes("game") ? "game" : e.captures[0])} alt="" loading="lazy" /> :
          <span className="gs-dir-card-blank">{e.video ? "▶" : state || "–"}</span>}
        <span>{e.label}</span>
        <small className="gs-muted">{state || timeAgo(e.created)}{e.errors ? ` · ${e.errors} error(s)` : ""}{e.video ? " · video" : ""}</small>
      </button>
    </li>
  );
}

const show = (v: unknown) => Array.isArray(v) ? v.map((x) => typeof x === "number" ? Math.round(x * 100) / 100 : x).join(", ") : typeof v === "number" ? String(Math.round(v * 100) / 100) : String(v);

function LiveRow({ e, busy, keep, undo }: { e: LiveEntry; busy: boolean; keep: () => void; undo: () => void }) {
  const ok = e.changes.filter((c) => c.ok);
  return (
    <li>
      <strong>“{e.text.slice(0, 80)}”</strong> <small className="gs-muted">· {timeAgo(e.at)}</small>
      {ok.length ? <div>{ok.map((c) => <div key={c.id + c.key} className="gs-muted">{c.object} › {c.label || c.key}: {show(c.before)} → <strong>{show(c.after)}</strong></div>)}</div>
        : <div className="gs-muted">{e.say || "nothing changed"}</div>}
      {ok.length && !e.undone && !e.kept ? (
        <span className="gs-row">
          <button className="n-btn is-sm" disabled={busy} onClick={keep}>Keep</button>
          <button className="n-btn is-ghost is-sm" disabled={busy} onClick={undo}>Undo</button>
        </span>
      ) : <small className="gs-muted">{e.kept ? "kept" : e.undone ? "undone" : ""}</small>}
    </li>
  );
}
