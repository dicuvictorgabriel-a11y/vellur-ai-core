import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { InlineNotification } from "@carbon/react";
import {
  Camera, ChevronDown, ChevronUp, Close, Flag, GameConsole, Maximize, Microphone, Play, Recording, Renew, Send,
  Settings as SettingsIcon, Stop, Time, VolumeUp,
} from "@carbon/icons-react";
import { api, uploadAttachment } from "../api/client";
import type { XboxLive, XboxWebRuntime } from "../api/types";
import { useAsync } from "../hooks";
import { navigate, type Route } from "../router";
import { errorMessage, timeAgo } from "../utils";
import { useGameBridge, type GameState, type LiveEvidence, type PadState } from "./live/bridge";
import { mergePads, usePhysicalPad } from "./live/physical";
import { HEALTH_LABEL, health, report, summary, type Diagnostics, type Health } from "./live/health";
import { DEFAULT_PAD, loadPad, savePad, type PadSettings } from "./live/pad";
import { VirtualPad } from "./live/VirtualPad";

/** Live Game Studio (docs/LIVE-GAME-STUDIO.md): the real game (same Godot project, assets and revision as the Xbox
 *  build, exported with the engine's official web template) running on this device, in a sandboxed frame. The game
 *  stays the main element; controls and feedback are collapsible. Nothing here is evidence about the console. */

interface Capture {
  id: number;
  kind: "screenshot" | "clip" | "recording" | "voice";
  blob: Blob;
  at: number; // game uptime (ms) when taken
  label: string;
}

const MAX_CAPTURES_BYTES = 55 * 1024 * 1024; // the attachment limit is 60 MB per request
const isTouch = () => typeof window !== "undefined" && window.matchMedia?.("(pointer: coarse)").matches;
const ext = (b: Blob) => (b.type.includes("png") ? "png" : b.type.includes("mp4") ? "mp4" : "webm");
const mb = (n: number) => `${(n / 1048576).toFixed(1)} MB`;
const clock = (ms: number) => {
  const s = Math.max(0, Math.round(ms / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
};

export function LiveView({ route }: { route: Route }) {
  const bid = Number(route.param) || 0;
  const info = useAsync(() => api.xboxLive(bid), [bid]);
  const [link, setLink] = useState("");
  const [running, setRunning] = useState(false);
  const [runKey, setRunKey] = useState(0);
  const [error, setError] = useState("");
  // iPhone Safari has no Fullscreen API for a page element: the stage then covers the viewport instead (2026-12-08).
  const [pseudoFull, setPseudoFull] = useState(false);
  const frame = useRef<HTMLIFrameElement>(null);
  const stage = useRef<HTMLDivElement>(null);
  const bridge = useGameBridge(frame, `${bid}:${runKey}:${link}`);
  const [bar, setBar] = useState(() => !isTouch()); // phones: the game first, controls one tap away
  const [padOn, setPadOn] = useState(isTouch);
  const [padCfg, setPadCfg] = useState<PadSettings>(loadPad);
  const [padSettings, setPadSettings] = useState(false);
  const [volume, setVolume] = useState(0.8);
  const [panel, setPanel] = useState(false);
  const [latest, setLatest] = useState<XboxLive | null>(null);
  const [diagOpen, setDiagOpen] = useState(false);
  const [feedbackSeed, setFeedbackSeed] = useState("");
  const [startedAt, setStartedAt] = useState(0);
  const [clock, setClock] = useState(() => Date.now());
  const data = info.data;
  const b = data?.build;

  const start = useCallback(async () => {
    setError("");
    try {
      const r = await api.xboxLiveLink(bid);
      setLink(r.url);
      setRunning(true);
      setRunKey((k) => k + 1);
      setStartedAt(Date.now());
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }, [bid]);

  useEffect(() => {
    setRunning(false);
    setLink("");
  }, [bid]);

  // Start as soon as the build is known to have a browser version (the owner opened Live Game to play it).
  useEffect(() => {
    if (b?.web?.available && !running && !link) void start();
  }, [b?.web?.available, running, link, start]);

  // When the game is up: audio on (the page's click counts as the user gesture through allow="autoplay"), volume,
  // and the rolling 30-second buffer (memory only, inside the game frame).
  useEffect(() => {
    if (!bridge.ready) return;
    bridge.call("resumeAudio").catch(() => undefined);
    bridge.call("setVolume", volume).catch(() => undefined);
    bridge.call("startBuffer", 30000).catch(() => undefined);
    frame.current?.focus();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [bridge.ready]);

  // Health is re-evaluated every two seconds while the game runs (a game that stops reporting becomes "Unresponsive").
  useEffect(() => {
    if (!running) return;
    const t = window.setInterval(() => setClock(Date.now()), 2000);
    return () => window.clearInterval(t);
  }, [running]);

  // New verified builds of the same game appear without reloading the page.
  useEffect(() => {
    if (!bid) return;
    const t = window.setInterval(() => {
      if (document.hidden) return;
      api.xboxLive(bid).then(setLatest).catch(() => undefined);
    }, 30000);
    return () => window.clearInterval(t);
  }, [bid]);
  const newer = (latest?.latest ?? data?.latest ?? 0) > bid ? (latest?.latest ?? data?.latest) : null;

  const stop = () => {
    bridge.send("padOff");
    setRunning(false);
    setLink("");
  };
  const restart = () => {
    bridge.send("padOff");
    setRunKey((k) => k + 1);
  };
  const fullscreen = async () => {
    const el = stage.current;
    if (!el) return;
    if (pseudoFull) { setPseudoFull(false); return; }
    if (typeof el.requestFullscreen !== "function" && !document.fullscreenElement) {
      setPseudoFull(true);
      setBar(false);
      return;
    }
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else {
        await el.requestFullscreen({ navigationUI: "hide" });
        const o = screen.orientation as ScreenOrientation & { lock?: (o: string) => Promise<void> };
        await o.lock?.("landscape").catch(() => undefined);
      }
    } catch {
      setPseudoFull(true);            // refused by the browser: cover the page instead of showing an error
      setBar(false);
    }
  };
  const changeVolume = (v: number) => {
    setVolume(v);
    bridge.send("setVolume", v);
  };
  const updatePad = (p: PadSettings) => {
    setPadCfg(p);
    savePad(p);
  };
  // Touch controller + a physical controller seen by this page, sent to the game as one standard gamepad.
  const virt = useRef<PadState | null>(null);
  const phys = useRef<PadState | null>(null);
  const [inputSeen, setInputSeen] = useState<"" | "yes" | "no">("");
  const check = useRef(0);
  const { send, call } = bridge;
  const verifyInput = useCallback(() => {
    // Did the game itself record the input? (its own controller history; a fact for the owner, not a guess)
    window.clearTimeout(check.current);
    check.current = window.setTimeout(() => {
      call<LiveEvidence>("evidence", 5)
        .then((ev) => setInputSeen(Array.isArray(ev?.inputs) && ev.inputs.length > 0 ? "yes" : "no"))
        .catch(() => setInputSeen("no"));
    }, 1200);
  }, [call]);
  useEffect(() => () => window.clearTimeout(check.current), []);
  const push = useCallback(() => {
    send("setPad", mergePads(virt.current, phys.current) || { axes: [0, 0, 0, 0], buttons: [] });
    verifyInput();
  }, [send, verifyInput]);
  const onPadState = useCallback((s: PadState) => { virt.current = s; push(); }, [push]);
  const onPadRelease = useCallback(() => {
    virt.current = null;
    if (phys.current) push();
    else send("padOff");
  }, [push, send]);
  const physName = usePhysicalPad(running && bridge.ready, useCallback((s: PadState | null) => { phys.current = s; push(); }, [push]));
  useEffect(() => setInputSeen(""), [runKey, bid]);

  if (!bid) return <div className="nova-view"><p className="n-empty-line">No build selected.</p></div>;
  const commit = b?.web?.source?.commit || "";
  const fps = typeof bridge.last?.fps === "number" ? Math.round(bridge.last.fps) : null;
  const h: Health = health({ running, ready: bridge.ready, startedAt, lastStateAt: bridge.lastStateAt, fps, diag: bridge.diag,
    visible: typeof document === "undefined" || !document.hidden, now: clock });
  const tone = h === "healthy" ? "ok" : h === "stopped" ? "muted" : h === "starting" || h === "warnings" || h === "degraded" ? "warn" : "bad";
  const status = h === "starting" ? "Loading the game…" : `${HEALTH_LABEL[h]}${bridge.ready && fps !== null && h !== "stopped" ? ` · ${fps} fps` : ""}`;
  const inputChip = running && (physName || inputSeen) ? (
    <span className={`n-chip lv-input is-${inputSeen === "no" ? "warn" : "ok"}`} data-testid="live-input"
      title={physName ? `Controller: ${physName}` : undefined}>
      <span className={`n-dot is-${inputSeen === "no" ? "warn" : "ok"}`} />
      {inputSeen === "no" ? "Game got no input" : inputSeen === "yes" ? "Game gets input" : "Controller connected"}
    </span>
  ) : null;

  return (
    <div className="lv-page" data-testid="live-game">
      {info.error ? <InlineNotification kind="error" lowContrast title="Live Game" subtitle={info.error} hideCloseButton /> : null}
      {error ? <InlineNotification kind="error" lowContrast title="Live Game" subtitle={error} onCloseButtonClick={() => setError("")} /> : null}
      <div className={`lv-stage${panel ? " has-panel" : ""}${pseudoFull ? " is-full" : ""}`} ref={stage} data-full={pseudoFull ? "page" : undefined}>
        <div className="lv-screen">
          {running && link ? (
            <iframe
              key={runKey}
              ref={frame}
              className="lv-frame"
              title={`${b?.name || "Game"} ${b?.version || ""}`}
              src={link}
              sandbox="allow-scripts allow-pointer-lock"
              // "*", not the default (the frame's src origin): the sandboxed frame has an opaque origin, which never
              // matches its src, so a browser that applies that rule (Safari on iPhone) denied it the controller.
              allow="gamepad *; autoplay *; fullscreen *"
              referrerPolicy="no-referrer"
              data-testid="live-frame"
            />
          ) : (
            <div className="lv-idle">
              <GameConsole size={32} />
              {b && !b.web?.available ? (
                <p>This build has no browser version. Only Godot 3.6 games get one, after NOVA's verification.</p>
              ) : (
                <button type="button" className="n-btn is-primary" onClick={() => void start()} disabled={!b}><Play size={16} /> Start</button>
              )}
            </div>
          )}
          {running && padOn ? <VirtualPad settings={padCfg} onState={onPadState} onRelease={onPadRelease} /> : null}
          {newer ? (
            <button type="button" className="n-chip lv-newer" onClick={() => navigate(`live/${newer}`)} data-testid="live-newer">
              <Renew size={16} /> New build ready · load it
            </button>
          ) : null}
        </div>

        <header className={`lv-bar n-panel${bar ? "" : " is-collapsed"}`} aria-label="Live Game controls">
          <button type="button" className="n-btn is-sm is-ghost" onClick={() => setBar(!bar)} aria-expanded={bar}
            aria-label={bar ? "Hide controls" : "Show controls"}>{bar ? <ChevronUp size={16} /> : <ChevronDown size={16} />}</button>
          {bar ? (
            <>
              <span className="lv-title">
                <b>{b?.name || "Game"}</b> {b?.version}
                <small>
                  build #{bid}{commit ? ` · ${commit.slice(0, 7)}` : ""}{b?.web?.source?.dirty ? " (uncommitted changes)" : ""} · {b?.web?.engine_version ? `Godot ${b.web.engine_version.split(".").slice(0, 2).join(".")}` : "Godot"} web
                </small>
              </span>
              <button type="button" className={`n-chip lv-status is-${tone}`} data-testid="live-status" data-health={h}
                aria-expanded={diagOpen} onClick={() => setDiagOpen(!diagOpen)} title="Runtime health: open the diagnostics">
                <span className={`n-dot is-${tone}`} />{status}
                {bridge.errors ? ` · ${bridge.errors} errors` : ""}
              </button>
              {inputChip}
              <span className="lv-actions">
                {data?.versions && data.versions.length > 1 ? (
                  <select className="n-control is-sm" aria-label="Version" value={bid} onChange={(e) => navigate(`live/${e.target.value}`)}>
                    {data.versions.map((v) => (
                      <option key={v.id} value={v.id}>{v.version} · #{v.id}{v.commit ? ` · ${v.commit.slice(0, 7)}` : ""} · {timeAgo(v.created)}</option>
                    ))}
                  </select>
                ) : null}
                {running ? (
                  <>
                    <button type="button" className="n-btn is-sm" onClick={restart}><Renew size={16} /> Restart</button>
                    <button type="button" className="n-btn is-sm" onClick={stop}><Stop size={16} /> Stop</button>
                  </>
                ) : (
                  <button type="button" className="n-btn is-sm is-primary" onClick={() => void start()} disabled={!b?.web?.available}><Play size={16} /> Start</button>
                )}
                {newer ? <button type="button" className="n-btn is-sm" onClick={() => navigate(`live/${newer}`)}><Renew size={16} /> Latest build</button> : null}
                <label className="lv-volume" title="Game volume">
                  <VolumeUp size={16} />
                  <input type="range" min={0} max={1} step={0.05} value={volume} onChange={(e) => changeVolume(Number(e.target.value))} aria-label="Game volume" />
                </label>
                <button type="button" className={`n-btn is-sm${padOn ? " is-active" : ""}`} aria-pressed={padOn} onClick={() => setPadOn(!padOn)}>
                  <GameConsole size={16} /> Touch controller
                </button>
                <button type="button" className="n-btn is-sm is-ghost" aria-label="Controller settings" onClick={() => setPadSettings(!padSettings)}><SettingsIcon size={16} /></button>
                <button type="button" className="n-btn is-sm" onClick={() => void fullscreen()}><Maximize size={16} /> Full screen</button>
                <button type="button" className={`n-btn is-sm${panel ? " is-active" : ""}`} aria-pressed={panel} onClick={() => setPanel(!panel)} data-testid="live-feedback-toggle">
                  <Flag size={16} /> Feedback
                </button>
                {b ? <button type="button" className="n-btn is-sm is-ghost" onClick={() => navigate(`agent/${b.task_id}`)}>Back to the request</button> : null}
              </span>
            </>
          ) : (
            <>
              <button type="button" className={`n-chip lv-status is-${tone}`} data-testid="live-status" data-health={h}
                aria-expanded={diagOpen} onClick={() => setDiagOpen(!diagOpen)} title="Runtime health: open the diagnostics">
                <span className={`n-dot is-${tone}`} />{status}{bridge.errors ? ` · ${bridge.errors}` : ""}
              </button>
              {inputChip}
              <button type="button" className="n-btn is-sm is-ghost" aria-label="Full screen" onClick={() => void fullscreen()}><Maximize size={16} /></button>
              <button type="button" className="n-btn is-sm is-ghost" aria-label="Feedback" aria-pressed={panel} onClick={() => setPanel(!panel)}><Flag size={16} /></button>
            </>
          )}
        </header>

        {diagOpen ? (
          <DiagnosticsPanel diag={bridge.diag} health={h} verified={b?.web?.runtime ?? null} lastStateAt={bridge.lastStateAt}
            onClose={() => setDiagOpen(false)}
            onSend={() => { setFeedbackSeed(`Runtime errors seen in Live Game (build #${bid}):\n${report(bridge.diag)}`); setPanel(true); setDiagOpen(false); }} />
        ) : null}
        {padSettings ? <PadSettingsPanel value={padCfg} onChange={updatePad} onClose={() => setPadSettings(false)} /> : null}
        {panel && b ? (
          <FeedbackPanel bid={bid} live={data} last={bridge.last} call={bridge.call} ready={bridge.ready} seed={feedbackSeed}
            diag={bridge.diag} onClose={() => { setPanel(false); setFeedbackSeed(""); }} />
        ) : null}
      </div>
      {running && inputSeen === "no" ? (
        <p className="lv-note is-warn" role="status" data-testid="live-input-help">
          The game did not record the controller input. Restart the game, or use Open in a new tab; if it still does not
          respond, send Feedback (it includes what the game recorded).
        </p>
      ) : null}
      <p className="lv-note">
        {data?.note || "The browser version of the same game. It runs on this device; it is not the Xbox build."} Keyboard and mouse work after
        you click the game; a controller connected to this device works as in the game itself.
      </p>
    </div>
  );
}

function DiagnosticsPanel({ diag, health: h, verified, lastStateAt, onClose, onSend }: {
  diag: Diagnostics;
  health: Health;
  verified: XboxWebRuntime | null;
  lastStateAt: number;
  onClose: () => void;
  onSend: () => void;
}) {
  const s = summary(diag);
  const [open, setOpen] = useState<string>("");
  const at = (ms: number | null) => (ms ? new Date(ms).toLocaleTimeString() : "—");
  return (
    <section className="lv-sheet lv-diag n-panel" aria-label="Runtime diagnostics" data-testid="live-diagnostics">
      <div className="nova-sectiontitle"><h2>Runtime health</h2>
        <button type="button" className="n-btn is-sm is-ghost" onClick={onClose} aria-label="Close diagnostics"><Close size={16} /></button></div>
      <p className="ag-hint"><b>{HEALTH_LABEL[h]}</b> on this device. Running means the game is up; healthy means it reports state and
        no errors. Last report from the game: {at(lastStateAt || null)}.</p>
      <dl className="lv-diag-facts">
        <div><dt>Errors</dt><dd data-testid="live-diag-errors">{s.errors}</dd></div>
        <div><dt>Unique</dt><dd>{s.unique}</dd></div>
        <div><dt>Rate (10 s)</dt><dd>{s.rate}/s</dd></div>
        <div><dt>Warnings</dt><dd>{s.warnings}</dd></div>
        <div><dt>Last error</dt><dd>{at(s.last)}</dd></div>
        <div><dt>Sources</dt><dd>{Object.entries(s.bySource).map(([k, v]) => `${k} ${v}`).join(", ") || "—"}</dd></div>
      </dl>
      <p className="ag-hint" data-testid="live-diag-verified">
        NOVA's sustained check of this build: {verified?.ran
          ? `${verified.verdict || "?"} (${verified.errors?.total ?? 0} errors in ${verified.seconds ?? "?"} s, Chromium, software rendering)`
          : "not run for this build (health not verified by NOVA)"}.
      </p>
      {s.list.length ? (
        <ul className="lv-diag-list">
          {s.list.slice(0, 30).map((g) => {
            const key = `${g.level}|${g.sig}`;
            return (
              <li key={key} className={`is-${g.level}`}>
                <button type="button" className="lv-diag-row" aria-expanded={open === key} onClick={() => setOpen(open === key ? "" : key)}>
                  <b>×{g.count}</b><span className="n-chip is-sm">{g.source}</span><span className="lv-diag-sig">{g.sig}</span>
                </button>
                {open === key ? <pre className="lv-diag-text">{g.text}</pre> : null}
              </li>
            );
          })}
        </ul>
      ) : <p className="ag-hint">No errors or warnings reported in this session.</p>}
      <div className="lv-diag-actions">
        <button type="button" className="n-btn is-sm is-primary" disabled={!s.list.length} onClick={onSend} data-testid="live-diag-send">
          <Send size={16} /> Send these errors in a revision
        </button>
      </div>
    </section>
  );
}

function PadSettingsPanel({ value, onChange, onClose }: { value: PadSettings; onChange: (p: PadSettings) => void; onClose: () => void }) {
  const row = (key: keyof Omit<PadSettings, "layout">, label: string, min: number, max: number, step: number) => (
    <label className="lv-setting">
      <span>{label} <b>{value[key].toFixed(2)}</b></span>
      <input type="range" min={min} max={max} step={step} value={value[key]} aria-label={label}
        onChange={(e) => onChange({ ...value, [key]: Number(e.target.value) })} />
    </label>
  );
  return (
    <section className="lv-sheet n-panel" aria-label="Touch controller settings">
      <div className="nova-sectiontitle"><h2>Touch controller</h2>
        <button type="button" className="n-btn is-sm is-ghost" onClick={onClose} aria-label="Close controller settings"><Close size={16} /></button></div>
      {row("opacity", "Opacity", 0.2, 1, 0.05)}
      {row("size", "Size", 0.7, 1.4, 0.05)}
      {row("deadzone", "Stick dead zone", 0, 0.4, 0.01)}
      {row("sensitivity", "Right stick sensitivity", 0.5, 2, 0.05)}
      <div className="n-seg" role="group" aria-label="Layout">
        <button type="button" aria-pressed={value.layout === "standard"} onClick={() => onChange({ ...value, layout: "standard" })}>Standard</button>
        <button type="button" aria-pressed={value.layout === "swapped"} onClick={() => onChange({ ...value, layout: "swapped" })}>Sticks swapped</button>
      </div>
      <button type="button" className="n-btn is-sm is-ghost" onClick={() => onChange(DEFAULT_PAD)}>Reset</button>
      <p className="ag-hint">Saved on this device in a cookie. Triggers are analog: touch near the top for a light pull, slide down to pull fully.</p>
    </section>
  );
}

function FeedbackPanel({ bid, live, last, call, ready, seed, diag, onClose }: {
  bid: number;
  live: XboxLive | null;
  last: GameState | null;
  call: <T>(cmd: string, ...args: unknown[]) => Promise<T>;
  ready: boolean;
  seed?: string;
  diag?: Diagnostics;
  onClose: () => void;
}) {
  const [captures, setCaptures] = useState<Capture[]>([]);
  const [marks, setMarks] = useState<{ at: number; label: string }[]>([]);
  const [text, setText] = useState(seed || "");
  useEffect(() => { if (seed) setText(seed); }, [seed]);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [sent, setSent] = useState("");
  const [recording, setRecording] = useState(false);
  const voice = useRef<{ rec: MediaRecorder; parts: Blob[]; stream: MediaStream } | null>(null);
  const seq = useRef(0);
  const bytes = useMemo(() => captures.reduce((n, c) => n + c.blob.size, 0), [captures]);
  const uptime = () => (typeof last?.t === "number" ? last.t : 0);
  const b = live?.build;

  const add = (kind: Capture["kind"], blob: Blob | null, label: string) => {
    if (!blob || !blob.size) throw new Error("nothing was captured");
    if (bytes + blob.size > MAX_CAPTURES_BYTES) throw new Error(`the captures would exceed ${mb(MAX_CAPTURES_BYTES)}; remove one first`);
    setCaptures((list) => [...list, { id: ++seq.current, kind, blob, at: uptime(), label }]);
  };
  const run = async (name: string, fn: () => Promise<void>) => {
    if (busy) return;
    setBusy(name);
    setError("");
    try {
      await fn();
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy("");
    }
  };
  useEffect(() => () => {
    voice.current?.stream.getTracks().forEach((t) => t.stop());
  }, []);

  const toggleRecording = () => run("rec", async () => {
    if (!recording) {
      if (!(await call<boolean>("startRecording"))) throw new Error("this browser cannot record the game");
      setRecording(true);
    } else {
      setRecording(false);
      add("recording", await call<Blob | null>("stopRecording"), "Recording");
    }
  });
  const toggleVoice = () => run("voice", async () => {
    if (!voice.current) {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const rec = new MediaRecorder(stream);
      const parts: Blob[] = [];
      rec.ondataavailable = (e) => { if (e.data.size) parts.push(e.data); };
      rec.start(1000);
      voice.current = { rec, parts, stream };
      window.setTimeout(() => { if (voice.current?.rec === rec) void toggleVoice(); }, 120000); // bounded: 2 minutes
    } else {
      const v = voice.current;
      voice.current = null;
      await new Promise<void>((resolve) => { v.rec.onstop = () => resolve(); v.rec.stop(); });
      v.stream.getTracks().forEach((t) => t.stop());
      add("voice", new Blob(v.parts, { type: v.rec.mimeType || "audio/webm" }), "Voice note");
    }
  });

  const submit = () => run("send", async () => {
    if (!b) return;
    if (!text.trim() && !captures.length && !marks.length) throw new Error("write what you saw, or add a capture or a mark");
    const ev = await call<LiveEvidence>("evidence", 60).catch(() => null);
    const files: File[] = captures.map((c, i) => new File([c.blob], `live-${bid}-${i + 1}-${c.kind}.${ext(c.blob)}`, { type: c.blob.type }));
    const evidence = {
      build: { id: bid, task_id: b.task_id, name: b.name, version: b.version, identity: b.identity, engine: b.web?.engine_version,
        source: b.web?.source },
      runtime: "browser (web export of the same Godot project; not the Xbox)",
      marks, captures: captures.map((c, i) => ({ file: files[i].name, kind: c.kind, game_time_ms: c.at, bytes: c.blob.size })),
      observed: ev, // what the game and the page recorded; labelled as observed
      diagnostics: diag ? summary(diag).list.slice(0, 40) : null, // every error/warning signature with its count
    };
    files.push(new File([JSON.stringify(evidence, null, 1)], `live-${bid}-evidence.json`, { type: "application/json" }));
    const ids: string[] = [];
    for (const f of files) ids.push((await uploadAttachment(f)).id);
    const player = (ev?.last?.probes?.player || last?.probes?.player || {}) as { position?: number[] };
    const pos = Array.isArray(player.position) ? player.position.map((n) => Number(n).toFixed(2)).join(", ") : "";
    const lines = [
      `Live playtest feedback from the browser build #${bid} (${b.name} ${b.version}, commit ${(b.web?.source?.commit || "unknown").slice(0, 12)}).`,
      "",
      text.trim() || "(no text: see the captures and marks)",
      "",
      "Observed by NOVA in the browser build (facts, not conclusions):",
      `- scene ${ev?.last?.scene ?? last?.scene ?? "unknown"}; ${typeof (ev?.last?.fps ?? last?.fps) === "number" ? `${Math.round(Number(ev?.last?.fps ?? last?.fps))} fps` : "fps unknown"}${pos ? `; player at (${pos})` : ""}`,
      `- console errors in the last minute: ${ev?.errors?.length ?? "unknown"}; controller events recorded: ${ev?.inputs?.length ?? 0}`,
      ...marks.map((m) => `- mark at game time ${clock(m.at)}: ${m.label}`),
      "",
      `Attached: ${files.map((f) => f.name).join(", ")}. Frames from a clip: ffmpeg -i <clip>.webm -vf fps=4 frames/%03d.png`,
      "The browser build runs on the viewer's device: reproduce and verify in the game itself; this is not evidence about the Xbox.",
    ];
    if (live?.ticket_id) await api.reviseTicket(live.ticket_id, { text: lines.join("\n"), attachments: ids });
    else await api.sendTaskMessage(b.task_id, lines.join("\n"), ids);
    setCaptures([]);
    setMarks([]);
    setText("");
    setSent(live?.ticket_id ? "Sent as a revision of the same request. NOVA builds a new version; it appears here when it is ready." :
      "Sent to the same task. A new build appears here when it is ready.");
  });

  return (
    <aside className="lv-panel n-panel" aria-label="Feedback" data-testid="live-feedback">
      <div className="nova-sectiontitle"><h2>Feedback</h2>
        <button type="button" className="n-btn is-sm is-ghost" onClick={onClose} aria-label="Close feedback"><Close size={16} /></button></div>
      {error ? <InlineNotification kind="error" lowContrast title="Feedback" subtitle={error} onCloseButtonClick={() => setError("")} /> : null}
      {sent ? <InlineNotification kind="success" lowContrast title="Sent" subtitle={sent} onCloseButtonClick={() => setSent("")} /> : null}
      <div className="lv-capture">
        <button type="button" className="n-btn is-sm" disabled={!ready || !!busy} onClick={() => run("shot", async () => add("screenshot", await call<Blob>("screenshot"), "Screenshot"))}>
          <Camera size={16} /> Screenshot
        </button>
        <button type="button" className="n-btn is-sm" disabled={!ready || !!busy} data-testid="live-save-clip"
          onClick={() => run("clip", async () => add("clip", await call<Blob>("clip", 30), "Last 30 seconds"))}>
          <Time size={16} /> Save last 30 s
        </button>
        <button type="button" className={`n-btn is-sm${recording ? " is-danger" : ""}`} disabled={!ready || (!!busy && busy !== "rec")} onClick={toggleRecording}>
          <Recording size={16} /> {recording ? "Stop recording" : "Record"}
        </button>
        <button type="button" className="n-btn is-sm" disabled={!ready} onClick={() => setMarks((m) => [...m, { at: uptime(), label: text.trim().split("\n")[0].slice(0, 80) || "marked" }])}>
          <Flag size={16} /> Mark this moment
        </button>
        <button type="button" className={`n-btn is-sm${voice.current ? " is-danger" : ""}`} disabled={!!busy && busy !== "voice"} onClick={toggleVoice}>
          <Microphone size={16} /> {voice.current ? "Stop voice note" : "Voice note"}
        </button>
      </div>
      {captures.length || marks.length ? (
        <ul className="lv-captures">
          {captures.map((c) => (
            <li key={c.id}>
              <b>{c.label}</b> · {clock(c.at)} · {mb(c.blob.size)}
              <button type="button" className="n-btn is-sm is-ghost" aria-label={`Remove ${c.label}`} onClick={() => setCaptures((l) => l.filter((x) => x.id !== c.id))}><Close size={16} /></button>
            </li>
          ))}
          {marks.map((m, i) => (
            <li key={`m${i}`}><Flag size={16} /> {clock(m.at)} · {m.label}
              <button type="button" className="n-btn is-sm is-ghost" aria-label="Remove mark" onClick={() => setMarks((l) => l.filter((_, j) => j !== i))}><Close size={16} /></button>
            </li>
          ))}
        </ul>
      ) : null}
      <textarea className="n-control lv-text" rows={4} value={text} onChange={(e) => setText(e.target.value)}
        placeholder="What happened? What should change?" aria-label="Feedback text" data-testid="live-feedback-text" />
      <button type="button" className="n-btn is-primary" disabled={!!busy || recording} onClick={submit} data-testid="live-send">
        <Send size={16} /> {busy === "send" ? "Sending…" : live?.ticket_id ? "Send as a revision" : "Send to the task"}
      </button>
      <p className="ag-hint">The game keeps only the last 30 seconds, in this tab's memory. Captures are sent only when you press send
        ({mb(bytes)} of {mb(MAX_CAPTURES_BYTES)}).</p>
    </aside>
  );
}
