/* NOVA Live Game Studio bridge, loaded in the <head> of a Godot 3.6 web export (or of a Unity build made with
 * NOVA's WebGL template, docs/UNITY.md) before the engine starts (docs/LIVE-GAME-STUDIO.md). NOVA serves the game in
 * a sandboxed frame (an opaque origin with no access to the dashboard, its cookies or its API), so the Live page
 * drives it only with postMessage: {nova: "live", id, cmd, args}
 * from window.parent, answered with {nova: "live", id, ok, result|error}; the game also posts {nova: "live", event:
 * "state" | "ready" | "error"}. The same functions are on window.__novaLive for tests in the frame itself:
 *
 *   setPad({axes:[lx,ly,rx,ry], buttons:[17 values 0..1]}) / padOff()
 *       A virtual controller in the W3C "standard" layout, returned by navigator.getGamepads() next to real pads, so
 *       the engine reads it exactly like a physical Xbox controller (Godot's own gamepad code, no key mapping).
 *   screenshot() -> Promise<Blob PNG>          the current frame (the WebGL context keeps its drawing buffer)
 *   clip(seconds) -> Promise<Blob>             the last N seconds of video + game audio from a rolling buffer
 *   startRecording() / stopRecording() -> Blob a manual recording
 *   evidence(seconds) -> object                build, snapshots from the game, console errors, controller history
 *   setVolume(0..1)
 *
 * Nothing is written to storage: the rolling buffer lives in memory, bounded by time and bytes. Blobs are sent to
 * the parent as structured clones; nothing here can reach NOVA's API.
 */
(function () {
  "use strict";
  var KEEP_STATES = 120, KEEP_LOGS = 300, KEEP_INPUT_MS = 60000, BUFFER_MS = 30000, BUFFER_MAX_BYTES = 40 * 1024 * 1024;
  // Which engine runs in this page: the Godot export loads this file plainly; NOVA's Unity WebGL template (docs/UNITY.md)
  // adds data-engine="unity". Only engine-specific fixes depend on it (the Godot trigger rescale below).
  var me = document.currentScript;
  var ENGINE = (me && me.getAttribute("data-engine")) || "godot3";
  var live = { states: [], logs: [], inputs: [], started: Date.now(), build: null, errors: 0, engine: ENGINE };
  window.__novaLive = live;

  /* ── sandbox: an opaque origin has no service workers or storage; hide what would throw so the engine starts ── */
  function hideIfThrows(proto, name) {
    try { if (proto && name in proto) void navigator[name]; } catch (e) {
      try { delete proto[name]; } catch (e2) { /* not configurable: leave it */ }
    }
  }
  hideIfThrows(window.Navigator && Navigator.prototype, "serviceWorker");

  /* ── console capture (bounded) ─────────────────────────────────────────────────────────────────────────────── */
  // Errors and warnings are also sent to the Live page, aggregated: once a second at most, one entry per distinct
  // message with its count (docs/RUNTIME-INTEGRITY.md). Godot prints "ERROR: …" and its "   at: f (file:line)" location
  // as two lines: they are joined. Nothing is dropped from the counts, only repeated texts.
  var pending = {}, pendingN = 0, lastKey = "";
  function queue(level, text) {
    if (/^\s+at: /.test(text) && pending[lastKey] && pending[lastKey].text.indexOf("\n") < 0) {
      pending[lastKey].text = (pending[lastKey].text + "\n" + text).slice(0, 800);
      return;
    }
    if (/^(WARNING|USER WARNING):/.test(text)) level = "warning";
    var key = level + "|" + text.split("\n")[0].slice(0, 300);
    if (pending[key]) pending[key].count++;
    else if (pendingN < 50) { pending[key] = { level: level, text: text.slice(0, 800), count: 1 }; pendingN++; }
    lastKey = key;
  }
  setInterval(function () {
    if (!pendingN) return;
    var items = Object.keys(pending).map(function (k) { return pending[k]; });
    pending = {}; pendingN = 0; lastKey = "";
    post({ event: "console", items: items });
  }, 1000);
  ["log", "warn", "error"].forEach(function (level) {
    var orig = console[level];
    console[level] = function () {
      try {
        var text = Array.prototype.map.call(arguments, function (a) { return typeof a === "string" ? a : String(a); }).join(" ");
        live.logs.push({ t: Date.now() - live.started, level: level, text: text.slice(0, 500) });
        if (level === "error") live.errors++;
        if (live.logs.length > KEEP_LOGS) live.logs.splice(0, live.logs.length - KEEP_LOGS);
        if (level !== "log") queue(level === "warn" ? "warning" : "error", text);
      } catch (e) { /* never break the game for a log line */ }
      return orig.apply(console, arguments);
    };
  });
  window.addEventListener("error", function (e) {
    var stack = e.error && e.error.stack ? String(e.error.stack).split("\n").slice(0, 4).join("\n") : "";
    var where = e.filename ? " (" + String(e.filename).split("/").pop() + ":" + (e.lineno || 0) + ")" : "";
    live.logs.push({ t: Date.now() - live.started, level: "error", text: String(e.message || e).slice(0, 500) });
    live.errors++;
    post({ event: "error", text: (String(e.message || e) + where + (stack ? "\n" + stack : "")).slice(0, 600) });
  });

  /* ── game snapshots (sent by the nova_live.gd autoload) ───────────────────────────────────────────────────── */
  live.state = function (s) {
    s.t = Date.now() - live.started;
    live.states.push(s);
    if (live.states.length > KEEP_STATES) live.states.splice(0, live.states.length - KEEP_STATES);
    live.last = s;
    post({ event: "state", state: s });
  };

  /* ── postMessage link with the Live page (the only way in or out of the sandbox) ──────────────────────────── */
  function post(msg) {
    if (window.parent === window) return;
    msg.nova = "live";
    try { window.parent.postMessage(msg, "*"); } catch (e) { /* a Blob or value that cannot be cloned */ }
  }
  var COMMANDS = ["setPad", "padOff", "setVolume", "resumeAudio", "screenshot", "startBuffer", "stopBuffer", "clip",
    "bufferInfo", "startRecording", "stopRecording", "recording", "evidence", "studio"];
  window.addEventListener("message", function (e) {
    var m = e.data;
    if (e.source !== window.parent || !m || m.nova !== "live" || COMMANDS.indexOf(m.cmd) < 0) return;
    if (!m.id) {                                   // id 0: controller frames, many per second, no reply
      try { live[m.cmd].apply(live, m.args || []); } catch (err) { /* ignored like a dropped input frame */ }
      return;
    }
    Promise.resolve().then(function () { return live[m.cmd].apply(live, m.args || []); }).then(
      function (result) { post({ id: m.id, ok: true, result: result === undefined ? null : result }); },
      function (err) { post({ id: m.id, ok: false, error: String((err && err.message) || err).slice(0, 300) }); });
  });
  window.addEventListener("load", function () { post({ event: "ready" }); });

  /* ── NOVA Game Studio (docs/GAME-STUDIO.md): commands for the Unity edit tools, answers and scene events ───── */
  // Unity games only: the page's command goes to the hidden NovaStudioBridge object; its answer comes back through
  // NovaStudio.jslib with the same request id. Edits made in the scene (handle drags, taps) arrive as events.
  var studioWaiting = {}, studioSeq = 0;
  live.studio = function (cmd, args) {
    if (ENGINE !== "unity") return Promise.reject(new Error("Game Studio edits Unity games"));
    if (!window.unityInstance) return Promise.reject(new Error("the game is still loading"));
    var rid = ++studioSeq;
    return new Promise(function (resolve, reject) {
      var timer = setTimeout(function () { delete studioWaiting[rid]; reject(new Error("the game did not answer (" + cmd + ")")); }, 15000);
      studioWaiting[rid] = [resolve, reject, timer];
      try {
        window.unityInstance.SendMessage("NovaStudioBridge", "Command", JSON.stringify({ rid: rid, cmd: String(cmd), args: args || [] }));
      } catch (e) { clearTimeout(timer); delete studioWaiting[rid]; reject(e); }
    });
  };
  live.studioReply = function (m) {
    var w = m && studioWaiting[m.rid];
    if (!w) return;
    delete studioWaiting[m.rid];
    clearTimeout(w[2]);
    if (m.ok) w[0](m.result); else w[1](new Error(String(m.error || "Game Studio command failed").slice(0, 300)));
  };
  live.studioEvent = function (data) { post({ event: "studio", data: data }); };

  /* ── WebGL: keep the drawing buffer so a screenshot reads the frame on screen ────────────────────────────── */
  var getContext = HTMLCanvasElement.prototype.getContext;
  HTMLCanvasElement.prototype.getContext = function (type, attrs) {
    if (type === "webgl" || type === "webgl2" || type === "experimental-webgl") {
      attrs = Object.assign({}, attrs || {}, { preserveDrawingBuffer: true });
    }
    return getContext.call(this, type, attrs);
  };

  /* ── audio: route the engine's output through a gain (volume) that also feeds the recorder ─────────────── */
  var AC = window.AudioContext || window.webkitAudioContext;
  var connect = AudioNode.prototype.connect;
  function tap(ctx) {
    if (!ctx.__nova) {
      var gain = ctx.createGain();
      connect.call(gain, ctx.destination);
      var dest = ctx.createMediaStreamDestination ? ctx.createMediaStreamDestination() : null;
      if (dest) connect.call(gain, dest);
      ctx.__nova = { gain: gain, dest: dest };
      live.audio = ctx;
      gain.gain.value = live.volume == null ? 1 : live.volume;
    }
    return ctx.__nova;
  }
  AudioNode.prototype.connect = function (target) {
    if (target && this.context && target === this.context.destination && this !== (this.context.__nova || {}).gain) {
      var args = Array.prototype.slice.call(arguments);
      args[0] = tap(this.context).gain;
      return connect.apply(this, args);
    }
    return connect.apply(this, arguments);
  };
  live.setVolume = function (v) {
    live.volume = Math.max(0, Math.min(1, Number(v) || 0));
    if (live.audio && live.audio.__nova) live.audio.__nova.gain.gain.value = live.volume;
  };
  live.resumeAudio = function () {
    if (live.audio && live.audio.state === "suspended") return live.audio.resume();
    return Promise.resolve();
  };

  /* ── virtual controller: a standard-mapping gamepad next to the real ones ───────────────────────────────── */
  var pad = {
    id: "NOVA virtual Xbox controller (STANDARD GAMEPAD)", index: 0, connected: false, mapping: "standard",
    timestamp: 0, axes: [0, 0, 0, 0],
    buttons: Array.apply(null, Array(17)).map(function () { return { pressed: false, touched: false, value: 0 }; }),
    vibrationActuator: null,
  };
  // A browser that denies the frame the Gamepad API throws here (Safari on iPhone, 2026-12-06); the engine then caught it
  // and saw no pads at all, so the virtual controller did nothing either. Denied means "no physical pads", never an error.
  var nativeGet = navigator.getGamepads ? navigator.getGamepads.bind(navigator) : function () { return []; };
  var realGet = function () { try { return nativeGet() || []; } catch (e) { return []; } };
  // Godot 3.6 feeds standard buttons 6/7 (LT/RT, 0..1) to the engine as full-range axes (-1..1); nova_live.gd maps
  // them as axes and this view rescales them, so the game reads 0 at rest and the true analog value when pressed
  // (physical and virtual pads alike). Everything else is passed through unchanged. Unity's Input System reads the
  // standard mapping's triggers as buttons 6/7 (0..1) itself, so Unity pages get the pads unchanged.
  function engineView(p) {
    if (ENGINE !== "godot3" || !p || p.mapping !== "standard" || !p.buttons || p.buttons.length < 8) return p;
    var buttons = Array.prototype.map.call(p.buttons, function (b, i) {
      return i === 6 || i === 7 ? { pressed: b.pressed, touched: b.touched, value: 2 * b.value - 1 } : b;
    });
    return { id: p.id, index: p.index, connected: p.connected, mapping: p.mapping, timestamp: p.timestamp,
      axes: p.axes, buttons: buttons, vibrationActuator: p.vibrationActuator || null };
  }
  function padsWithVirtual() {
    var real = Array.prototype.slice.call(realGet() || []);
    if (pad.connected) {
      var slot = real.length;
      for (var i = 0; i < real.length; i++) { if (!real[i]) { slot = i; break; } }
      pad.index = slot;
      real[slot] = pad;
    }
    return real.map(engineView);
  }
  try { navigator.getGamepads = padsWithVirtual; } catch (e) { /* read-only in some browsers */ }
  function announce(type) {
    var ev = new Event(type);
    Object.defineProperty(ev, "gamepad", { value: pad });
    window.dispatchEvent(ev);
  }
  var lastInput = "";
  function recordInput(source, axes, buttons) {
    var key = source + axes.map(function (a) { return a.toFixed(2); }).join(",") + "|" + buttons.map(function (b) { return b > 0.5 ? 1 : 0; }).join("");
    if (key === lastInput) return;
    lastInput = key;
    var now = Date.now() - live.started;
    live.inputs.push({ t: now, source: source, axes: axes.map(function (a) { return Math.round(a * 100) / 100; }),
      pressed: buttons.reduce(function (acc, b, i) { if (b > 0.5) acc.push(BUTTON_NAMES[i] || i); return acc; }, []),
      lt: Math.round((buttons[6] || 0) * 100) / 100, rt: Math.round((buttons[7] || 0) * 100) / 100 });
    while (live.inputs.length && now - live.inputs[0].t > KEEP_INPUT_MS) live.inputs.shift();
  }
  var BUTTON_NAMES = ["A", "B", "X", "Y", "LB", "RB", "LT", "RT", "View", "Menu", "LS", "RS", "Up", "Down", "Left", "Right", "Guide"];
  live.setPad = function (s) {
    var axes = (s && s.axes) || [0, 0, 0, 0], buttons = (s && s.buttons) || [];
    for (var a = 0; a < 4; a++) pad.axes[a] = Math.max(-1, Math.min(1, Number(axes[a]) || 0));
    for (var b = 0; b < 17; b++) {
      var v = Math.max(0, Math.min(1, Number(buttons[b]) || 0));
      pad.buttons[b] = { pressed: v > 0.5, touched: v > 0, value: v };
    }
    pad.timestamp = performance.now();
    if (!pad.connected) { pad.connected = true; announce("gamepadconnected"); }
    recordInput("virtual", pad.axes, pad.buttons.map(function (x) { return x.value; }));
  };
  live.padOff = function () {
    if (!pad.connected) return;
    live.setPad({ axes: [0, 0, 0, 0], buttons: [] });      // release everything first: no stuck buttons
    pad.connected = false;
    announce("gamepaddisconnected");
  };
  // Physical controllers: sampled for the input history only (the engine reads them itself).
  setInterval(function () {
    var real = realGet() || [];
    for (var i = 0; i < real.length; i++) {
      var p = real[i];
      if (p && p !== pad && p.connected) recordInput("gamepad:" + i, Array.prototype.slice.call(p.axes, 0, 4),
        Array.prototype.map.call(p.buttons, function (b) { return b.value; }));
    }
  }, 50);
  document.addEventListener("visibilitychange", function () { if (document.hidden) live.padOff(); });
  window.addEventListener("blur", function () { if (pad.connected) live.setPad({ axes: [0, 0, 0, 0], buttons: [] }); });

  /* ── frames, rolling clip buffer and manual recording ──────────────────────────────────────────────────── */
  function canvas() { return document.getElementById("canvas") || document.querySelector("canvas"); }
  live.screenshot = function () {
    return new Promise(function (resolve, reject) {
      var c = canvas();
      if (!c) return reject(new Error("the game has not started"));
      c.toBlob(function (b) { b ? resolve(b) : reject(new Error("no frame")); }, "image/png");
    });
  };
  function mime() {
    var list = ["video/webm;codecs=vp8,opus", "video/webm", "video/mp4;codecs=avc1,mp4a.40.2", "video/mp4"];
    if (!window.MediaRecorder) return "";
    for (var i = 0; i < list.length; i++) if (MediaRecorder.isTypeSupported(list[i])) return list[i];
    return "";
  }
  function stream() {
    var c = canvas();
    if (!c || !c.captureStream) return null;
    var s = c.captureStream(30);
    var dest = live.audio && live.audio.__nova && live.audio.__nova.dest;
    if (dest) dest.stream.getAudioTracks().forEach(function (t) { s.addTrack(t); });
    return s;
  }
  var ring = null;
  live.bufferInfo = function () {
    return ring ? { seconds: Math.round((ring.chunks.length ? ring.chunks[ring.chunks.length - 1].t - (ring.chunks[0] || { t: 0 }).t : 0) / 1000),
      bytes: ring.bytes + (ring.head ? ring.head.size : 0), mime: ring.mime, audio: !!(live.audio && live.audio.__nova && live.audio.__nova.dest) } : null;
  };
  live.startBuffer = function (ms) {
    if (ring || !mime()) return !!ring;
    var s = stream();
    if (!s) return false;
    var keep = ms || BUFFER_MS;
    var rec = new MediaRecorder(s, { mimeType: mime(), videoBitsPerSecond: 2500000 });
    ring = { rec: rec, head: null, chunks: [], bytes: 0, mime: rec.mimeType || mime(), keep: keep };
    rec.ondataavailable = function (e) {
      if (!e.data || !e.data.size) return;
      if (!ring.head) { ring.head = e.data; return; }        // the container header (needed to play later chunks)
      ring.chunks.push({ t: Date.now(), blob: e.data });
      ring.bytes += e.data.size;
      var now = Date.now();
      while (ring.chunks.length && (now - ring.chunks[0].t > keep + 1000 || ring.bytes > BUFFER_MAX_BYTES)) {
        ring.bytes -= ring.chunks.shift().blob.size;
      }
    };
    rec.start(1000);
    return true;
  };
  live.stopBuffer = function () {
    if (ring) { try { ring.rec.stop(); } catch (e) {} ring = null; }
  };
  live.clip = function (seconds) {
    return new Promise(function (resolve, reject) {
      if (!ring || !ring.head) return reject(new Error("the gameplay buffer is not running yet"));
      ring.rec.requestData();
      setTimeout(function () {
        var since = Date.now() - 1000 * (seconds || 30);
        var parts = [ring.head].concat(ring.chunks.filter(function (c) { return c.t >= since; }).map(function (c) { return c.blob; }));
        resolve(new Blob(parts, { type: ring.mime }));
      }, 250);
    });
  };
  var manual = null;
  live.startRecording = function () {
    if (manual || !mime()) return false;
    var s = stream();
    if (!s) return false;
    var rec = new MediaRecorder(s, { mimeType: mime(), videoBitsPerSecond: 2500000 });
    manual = { rec: rec, parts: [], started: Date.now(), bytes: 0 };
    rec.ondataavailable = function (e) {
      if (e.data && e.data.size && manual) {
        manual.parts.push(e.data);
        manual.bytes += e.data.size;
        if (manual.bytes > BUFFER_MAX_BYTES) live.stopRecording();   // bounded: stops itself at the limit
      }
    };
    rec.start(1000);
    return true;
  };
  live.stopRecording = function () {
    return new Promise(function (resolve) {
      if (!manual) return resolve(null);
      var m = manual;
      m.rec.onstop = function () { resolve(new Blob(m.parts, { type: m.rec.mimeType || mime() })); };
      manual = null;
      try { m.rec.stop(); } catch (e) { resolve(new Blob(m.parts, { type: mime() })); }
    });
  };
  live.recording = function () { return manual ? Math.round((Date.now() - manual.started) / 1000) : null; };

  /* ── evidence for a feedback report: bounded, targeted, around "now" ───────────────────────────────────── */
  live.evidence = function (seconds) {
    var win = 1000 * (seconds || 30), now = Date.now() - live.started;
    var near = function (x) { return now - x.t <= win; };
    return {
      build: live.build, runtime: { userAgent: navigator.userAgent, width: (canvas() || {}).width, height: (canvas() || {}).height,
        uptime_s: Math.round(now / 1000), audio: !!live.audio, virtual_pad: pad.connected },
      last: live.last || null,
      states: live.states.filter(near),
      errors: live.logs.filter(function (l) { return l.level !== "log" && near(l); }).slice(-60),
      log_tail: live.logs.slice(-40),
      inputs: live.inputs.filter(near).slice(-400),
    };
  };
})();
