# Live Game Studio: play the real game from a phone, send feedback as a revision

Status: P0 implemented 2026-12-06. The Xbox-first investigation is open: the console tests in section 4 need the owner.

## 1. What exists now

```
Xbox request (Godot 3.6) ──runner──► nova-xbox build   → signed UWP package       → Xbox card: Deploy / Launch (unchanged)
                                 └─► nova-xbox web     → web.zip (same project)   → controller: builds/<id>/web/
Owner's phone or PC ── Live Game page (#/live/<build>) ── sandboxed frame ── /autopilot/live/<12-hour token>/index.html
      touch controller / physical pad / keyboard ──postMessage──► nova-live.js ──► the engine's own Gamepad API input
      Feedback: screenshot · last 30 s · recording · mark · text · voice ──► attachments ──► POST /tickets/{id}/revise
```

- **Same game, same revision.** `nova-xbox web` exports the request's own Godot project with Godot 3.6's official
  `webassembly_release.zip` template, pinned by SHA-256 in `engines/godot3/engine.json` and fetched by `fetch.py`. It uses
  the same scripts, scenes, assets and commit as the Xbox package. It is not a JavaScript re-creation. The runner builds
  it after the Xbox build (`web_build`), and the controller fetches it and unpacks it. Only flat files of known types are
  accepted; anything else refuses the whole build. The page shows the build, its version, the source commit (flagged when
  there were uncommitted changes) and the engine.
- **Bridge, added only to the browser build:**
  - `addons/nova_live/nova_live.gd` (autoload) reports twice a second: fps, frame and physics ms, draw calls, memory,
    scene, pause, enemies, and `nova_state()` of the scene, the player and `nova_probe` nodes.
  - `nova-live.js`:
    - adds the virtual controller as a W3C standard gamepad;
    - keeps the WebGL drawing buffer for screenshots;
    - routes game audio through a gain node (volume + recorder);
    - keeps a rolling 30 s clip buffer (`MediaRecorder`, 40 MB cap), manual recording, a 300-line console log and 60 s of
      input history.
- **Godot 3.6 web bug fixed:** the web platform sends the standard pad's LT/RT as axes 6/7, but its built-in mapping
  expects buttons b6/b7, so browsers lose both triggers, for physical pads too. The bridge registers the same mapping with
  `a6/a7` and rescales the trigger values. The real-engine test proves that rest reads 0, 0.1 / 0.4 / 0.6 / 1 read
  exactly, and release returns to 0.
- **Isolation:** the game is agent-written code, so it is served like agent previews.
  - The headers are `CSP: sandbox allow-scripts allow-pointer-lock`, plus `nosniff` and `no-referrer`.
  - The game runs in an opaque origin: no cookies, no NOVA API, no access to the page, no storage.
  - It is reachable only through a 12-hour token that only a logged-in owner can mint (`POST …/builds/{id}/live-link`).
  - The page talks to it only with `postMessage`, from a fixed command list, and checks the message source on both sides.
  - Everything the frame sends is treated as data.
- **Live Game page** (`frontend/src/views/LiveView.tsx`), opened from the request's Xbox card ("Play in browser"; not a
  top-level destination):
  - The game is the main element. The toolbar collapses, and starts collapsed on phones.
  - Controls: Start / Stop / Restart, version select (every playable build of the same game), Latest build, full screen
    (landscape lock where the browser allows it), volume, status (loading / running · fps / errors), build and commit.
  - A "New build ready" chip is checked every 30 s.
- **Touch controller** (`views/live/VirtualPad.tsx`, `pad.ts`):
  - Controls: both sticks, analog LT/RT (slide down to pull further), LB/RB, ABXY, D-pad, View/Menu, LS/RS.
  - Multitouch: each control owns its own pointer.
  - Settings: opacity, size, dead zone (radial, rescaled), right-stick sensitivity, swapped layout. They are stored in a
    cookie; the dashboard never uses localStorage.
  - It releases everything on pointer cancel, blur, a hidden tab or close.
- **Feedback → revision.**
  - Screenshot, "Save last 30 s", manual recording, mark this moment (game time), text and an optional voice note
    (microphone, at most 2 minutes, only on request).
  - Send uploads the captures plus `evidence.json` as attachments. The evidence holds build, commit, engine, marks, the
    game's state snapshots, console errors and input history, labelled "observed". It then calls
    `POST /tickets/{id}/revise` on the same request, or the same task when there is no ticket.
  - The revision text is deterministic, with no AI call during capture: build, commit, scene, fps, player position, error
    count, marks, attachment names, and an ffmpeg frame-extraction hint. It says that the browser build is not evidence
    about the Xbox.
  - Buffers are bounded and in memory. There is no continuous recording beyond the last 30 s.
- **Build history and rollback:** every verification is its own build (`xbox_builds`), and the 30 newest per game are
  kept with their browser build. The version select switches builds; nothing creates a new project per revision.

## 2. Strategy decision (measured, no paid infrastructure)

| Strategy | What it is | Verdict | Evidence |
|---|---|---|---|
| A. Engine web export of the same project | Godot 3.6 official web template | **Chosen for P0** | Works with NEXUS 0.4 and the fixture. Zero server cost: it runs on the viewer's GPU. Gamepad, audio and capture are native browser APIs. |
| B. Native build streamed from the owner's home PC | Sunshine + Moonlight-web / Selkies (WebRTC) | Optional, needs owner installs | No NOVA server load. It streams a Windows build or a capture card (see 4.3), not a Dev Mode app. To be evaluated only if A is not enough. |
| C. Render on the VPS | Software rendering (2 vCPU, 4 GB, no GPU) | Rejected | In this sandbox (4 vCPU) NEXUS rendered at 1–2 fps under SwiftShader; the VPS is smaller and also hosts production sites. |
| D. Rented GPU | e.g. the existing HyperAI workspace | Not provisioned | Costs money; the brief forbids it before A–C. HyperAI has no display or encoder path set up. |

Limits of A, said plainly:
- Performance is the phone's, not the Xbox's.
- GDNative native libraries do not run in the browser; the game's GDScript fallback runs there.
- The web template has no threads.
- Very large games take long to download (NEXUS: 34 MB, about 9 MB of it the engine).
- iOS Safari supports WebGL 2 and the Gamepad API, but it was not tested here.
- 2026-12-06, owner on an iPhone: in Live Game neither the touch controller nor a physical Xbox controller moved the
  game (the same game opened top-level worked). Probable cause: the frame's `allow="gamepad"` means the frame's src
  origin, which never matches the sandbox's opaque origin, so the frame was denied the Gamepad API; `getGamepads()`
  then threw and the engine saw no pads, the virtual one included. Fixes: `allow="gamepad *; autoplay *; fullscreen *"`;
  nova-live.js treats a denied API as "no physical pads" (new builds); the page also reads physical controllers itself
  and forwards them like the touch controller; a toolbar chip shows whether the game itself recorded the input.
  Reproduced and verified with a denied frame in Chromium (`e2e/live-input.spec.ts`). Real Safari is still untested.
- Same day, CHAOS build #72 on the iPhone: the Live Game error counter grew by ~16-17 per second on the main menu. The
  counter counts uncaught exceptions in the frame. With the Gamepad API denied, nova-live.js sampled `getGamepads()`
  every 50 ms for the controller history and each call threw `Uncaught SecurityError`, i.e. up to 20 per second.
  Reproduced in Chromium with the previous nova-live.js (0 -> 84 errors in 4 s, all "Uncaught SecurityError"); with the
  fix the count stays 0 (regression check in `e2e/live-input.spec.ts`). This matches the recording, but the iPhone's
  own messages were not seen; the game's own console errors are counted separately (Live Game health).

## 3. Measurements (this sandbox, 2026-12-06)

| Measure | Value |
|---|---|
| `nova-xbox web` on NEXUS 0.4 (commit ae0481d) | 15 s; 34.2 MB: `index.wasm` 19.8 MB, `index.pck` 14.1 MB, JS 0.35 MB |
| `nova-xbox web` on the fixture | about 15 s; 20.2 MB |
| NEXUS boot to the first game snapshot, headless Chromium + SwiftShader (software GL) | 17–19 s; 1–2 fps (software rendering, not representative of a phone GPU) |
| NEXUS through the virtual pad | A started a match from the menu; the left stick moved the player (z 22.0 → 20.4) |
| Fixture through the virtual pad (real engine) | All axes, both analog triggers and 16 buttons read exactly; 9 simultaneous buttons; release on hidden tab; nothing held after disconnect |
| 30 s buffer → clip | WebM VP8 + Opus. One run had 74 video frames and the fixture's 440 Hz tone at −27.5 dB max, through the volume gain node |
| Screenshot | PNG at canvas size (960×540 here) |

No phone, real GPU or Xbox numbers exist yet: those come from the owner (section 5).

## 4. Xbox-first investigation

### 4.1 Three things that must not be confused

| | Retail Remote Play / cloud | UWP Developer Mode (owner's console now) | GDK development kit |
|---|---|---|---|
| What | Xbox app streams a console in Retail mode to a phone or PC (xHome) | Dev Home; sideloaded UWP apps via Device Portal | Licensed developers (ID@Xbox / partners), GDK under NDA |
| Runs NOVA's games | No: sideloaded apps cannot be installed in Retail mode | **Yes** (that is how NOVA deploys) | Would need a GDK build (restricted SDK, never accepted for the owner) |
| Remote viewing | Yes, as a retail feature | Device Portal screenshots (still images) | Devkit tools (not available to us) |

### 4.2 What was found (sources) and what is not known

- Microsoft's pages (learn.microsoft.com, news.xbox.com, xbox.com) are blocked by this environment's network policy, so
  no Microsoft page was re-read for this work. Nothing below about Microsoft features is verified here.
- Open-source xHome/xCloud clients (XStream, XStreaming, XStreamingDesktop) implement the **retail** remote-play
  protocol with an Xbox account. They stream a console in Retail mode. No source found says that Remote Play works while
  the console is in Developer Mode. That is why it is test 1 below, not an assumption.
- `ha-xbox-dev-mode` and the xboxoneresearch wiki describe Device Portal endpoints in Developer Mode: app management,
  screenshots, performance and ETW. NOVA's relay already uses that same Device Portal path (deploy, launch, stop,
  screenshot).
- The "retail console as devkit" news of 2026-12-02 could not be read here. NOVA does not assume anything from it. If the
  owner shares the text, it is evaluated against the rules (no restricted SDK accepted for the owner, no bypass of
  platform security).
- Dev Mode Companion: availability is unknown (Microsoft Store page not reachable); test 3.

### 4.3 Routes, in order

1. **Device Portal, read-only measurement (implemented now):** relay 1.2.0 action `probe`, Settings → Xbox console →
   "Measure console capabilities".
   - It sends GET requests to OS info, Xbox info, performance, running title, remote-input controllers, ETW providers
     and WER reports.
   - It times 5 screenshots and reports what the console answered.
   - Only whitelisted facts are kept, and nothing is changed on the console. The test with a mock Device Portal proves a
     secret key is filtered.
2. **If Remote Play works in Developer Mode** (test 1): the owner uses the Xbox app on the phone directly. NOVA adds only
   a link and the feedback panel next to it. That needs no NOVA streaming at all.
3. **HDMI capture on the home PC** (works in any console mode): a UVC HDMI capture device on the relay PC, streamed with
   Sunshine/Moonlight-web or Selkies, or captured with FFmpeg for clips. It needs hardware: **only with the owner's
   approval**. Input would still go through the physical controller in the owner's hand.
4. **In-game streaming module** (P3, not started): the UWP game captures its own swap chain, encodes it (Media
   Foundation) and sends it over WebRTC. It is heavy and its overhead on the console is unknown. It is attempted only if
   1–3 fail, and rejected if UWP restrictions block encoding or networking.

### 4.4 Mandatory console tests: only the owner can run them

| # | Test | How | NOVA records |
|---|---|---|---|
| 1 | Remote Play while in Developer Mode | Phone Xbox app → Remote Play, with the console in Dev Mode (Dev Home open, then a NOVA game launched) | owner's answer: works / blocked + message |
| 2 | Open-source clients connect | XStreaming / XStreamingDesktop on the PC, same conditions | owner's answer |
| 3 | Dev Mode Companion available | Microsoft Store on the PC | owner's answer |
| 4 | Device Portal screenshots and diagnostics | **"Measure console capabilities"** (relay 1.2.0) | endpoints, timings, screenshots per second (automatic) |
| 5 | Video/audio capture performance | Probe screenshot timing; audio has no Device Portal path | screenshot fps; audio: not available via Device Portal |
| 6 | Input forwarding | Probe `/ext/remoteinput/controllers` status (read-only; nothing is sent) | whether the endpoint exists |
| 7 | Direct / Remote Connect | Phone Xbox app → console → Remote features, in Dev Mode | owner's answer |
| 8 | What the devkit program unlocks | Owner checks their Partner Center / ID@Xbox status; NOVA never applies or accepts a licence | owner's answer |

## 5. Verification states (kept separate, never inferred)

| State | Set by |
|---|---|
| browser build exported | `nova-xbox web` facts on the build (`facts.web.ok`) |
| browser build verified with the real engine | `tests/test_live.py` (CI, headless Chromium, emulated device) |
| played on the owner's phone or PC | only the owner (feedback sent from the Live page is their own report) |
| Xbox stages (native build … launched, hardware_verified, owner_accepted) | unchanged (docs/XBOX.md); nothing in the browser touches them |

## 6. Runtime capability registry

`app/intelligence/engines.json` → each engine's `live_runtime` (mode, status, input, capture, limits) with its own
levels (`live_levels`). They are kept apart from the Xbox capability levels, so a confirmed Xbox build never upgrades a
browser capability, or the other way round.

- godot3: `web_export`, `build_verified`.
- kit: `unavailable` (native D3D11 only).
- Flax: evaluated, not integrated (docs/FLAX.md).

Xbox prompts tell agents to keep games working in the browser build, which needs the GDScript fallback.

## 7. Agent playtesting

Agents already play the native build headless (`nova-xbox playtest`, docs/GAMECRAFT.md). The browser build adds a second,
cheap runtime with the same state probes: `tests/live_check.cjs` shows how to drive it with a virtual pad and read
`nova_state` back. A future step is to let the quality gate run a short browser smoke test. It is not wired yet, so it is
not claimed.

## 8. Tests

- `autopilot/tests/test_live.py`:
  - the bridge: bounded buffers, message-only, no storage;
  - the template pin;
  - store, serve sandboxed, expire, refuse unsafe zips, version list, the revision target;
  - **the real engine** (fixture `tests/fixtures/live-pad`): sticks, analog triggers, every button, simultaneity, release
    on a hidden tab, disconnect, a screenshot PNG, a clip with audio and video tracks (ffprobe), evidence, and an opaque
    origin with no parent or storage access.
- `frontend/e2e/live.spec.ts` (preview, with `dev/live-demo` standing in for the engine):
  - entry from the Xbox card;
  - three fingers at once (stick + A + RT);
  - an analog light pull;
  - release on blur;
  - Save last 30 s + screenshot + mark + send, with three attachments and the deterministic text.
- `autopilot/tests/test_xbox_relay.py`: the read-only probe.
