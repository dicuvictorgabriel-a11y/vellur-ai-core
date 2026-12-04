# NOVA Project Console — native Xbox games (2026-12-04)

The owner creates a Service Desk request of type **Xbox game** (or any request that mentions the Xbox). NOVA's agent
writes the game, NOVA compiles it **natively** for Xbox (x64 UWP, Direct3D 11, controller), packages and signs it, and
the owner's **home relay** installs, updates and launches it on the physical Xbox Series X in Developer Mode.
Browser games, WebView, streaming, remote desktop and PC-only builds are not used anywhere in this path.

```
Service Desk request (type "Xbox game")
  → OpenCode agent in the agent container: edits src/*.cpp, runs `nova-xbox test` / `nova-xbox build`  (skill nova-xbox-game)
  → NOVA verification (runner, trusted): headless gameplay tests + native build + PE audit + package   (quality gate)
  → controller (app/xbox.py): fetch unsigned .msix → sign with the installation's certificate → build store
  → owner clicks Deploy / Launch                       (Service Desk → request → Overview → Xbox card)
  → home relay on a Windows PC (outbound HTTPS poll)  → Device Portal on the LAN (pinned certificate)  → Xbox
  → owner confirms "It works on my Xbox"              (the only way to reach "Hardware verified")
```

## Status: implemented · verified · unverified

| Part | State | Evidence |
| --- | --- | --- |
| Kit (`agent/xbox/kit`): UWP CoreApplication host, D3D11 renderer, Windows.Gaming.Input + vibration, LocalState log | **implemented, compiles** | cross-compiled with llvm-mingw 20261117 (clang 23.1.6), PE x64 + AppContainer, only UWP API-set/D3D imports |
| HLSL shaders (SM 4.0, compiled at start-up by D3DCompiler_47) | **validated at build time** | every entry point passes `glslangValidator -D` (HLSL front end) |
| FIRST CONTACT game (`agent/xbox/games/first-contact`) | **implemented; 32/32 headless gameplay checks pass** | `nova-xbox test`; movement, look, collision, beacons, rumble, pause menu, quit, FPS, unplugged controller |
| `nova-xbox` (init/test/build/audit/doctor), object cache | **implemented, tested** | `tests/test_xbox.py` runs a real native build (CI installs the same pinned toolchain) |
| Package (openappx 0.7.0 pack, inspect) and signing (controller) | **implemented, tested** | signed package re-inspected: digests AXBM/AXCT/AXPC verified, publisher = certificate subject |
| Quality gate checks `xbox_tests`, `xbox_build`, `xbox_audit`, `xbox_package` | **implemented, tested** | `tests/test_xbox.py` |
| Build store, delivery states, jobs, relay pairing/poll/result API, UI | **implemented, tested** | `tests/test_xbox.py`, `tests/test_xbox_relay.py`, preview screenshots |
| Home relay (`app/static/xbox-relay/`) | **implemented, tested against a mock Device Portal** | HTTPS + Basic auth + CSRF mock (`tests/xbox_portal_mock.py`); not a console |
| Install / launch on the owner's Xbox | **UNVERIFIED** | needs the owner's console; nothing here has run on hardware |
| Runtime: D3DCompile available to a UWP app on Xbox; a mingw-built UWP exe starting on Xbox | **UNVERIFIED (main risks)** | precedent: RetroArch/Dolphin UWP compile HLSL at runtime on Xbox; openappx/nixbox proved Linux-built UWP apps on Xbox, but with clang-cl/MSVC CRT, not mingw's UCRT build |
| Frame rate on the console | **UNVERIFIED** | the HUD shows FPS/frame time on the TV; the owner reads it |

Nothing in this document claims that the game runs on the Xbox. The first deployment is the experiment.

## Research and decisions (by evidence)

| Candidate | What it is (checked in its repository) | Verdict |
| --- | --- | --- |
| **openappx** (gianlucamazza/openappx 0.7.0, MIT) | pure-Python pack/sign/inspect + Device Portal client; *observed* installing and launching a Linux-built UWP app on an Xbox Series S | **used** for packaging, signing, inspection and deployment |
| **llvm-mingw** (mstorsjo, 20261117) | open-source clang/lld + mingw-w64 with a `*-mingw32uwp` target and WinRT ABI headers | **used** as the compiler: no Microsoft SDK download, so no licence is accepted on the owner's behalf |
| **nixbox** (mbrock) | Nix flake: pinned Windows SDK + clang/lld + openappx; proven on an Xbox Series X (D3D12 + XAML) | not used by default: downloads the Microsoft Windows SDK (licence acceptance) and needs a Nix store of several GB; the documented **fallback** if the mingw path fails on hardware |
| **uwp-crossbuild** | MSVC headers/CRT via xwin + Wine tools for XAML/C++/WinRT | not used: requires `--accept-license` for Microsoft's SDK/CRT; same fallback category |
| **xbox/cli** (Microsoft) | Partner Center / Store / PlayFab operations for published titles | not applicable: no Developer Mode sideloading; needs a Partner Center seller account |
| **XBOX-Godot-Sample** (Microsoft) | Godot 4 GDExtensions for the GDK **on PC** | not applicable: GDK console builds need licensed ID@Xbox access; this sample targets Windows PCs |
| **Godot** | engine | not used: Godot 4 has no UWP export; Godot 3's UWP export needs Windows/MSVC templates. Building a full engine on the VPS was also out of the footprint |
| **Tailscale** | mesh VPN | not used: the Xbox cannot run it, so a home device is needed anyway, plus a third-party account; the relay needs neither |

Why a small kit instead of an engine: no suitable engine produces Xbox Developer Mode UWP packages from Linux without
Microsoft's SDK. The kit is a thin adapter over the OS APIs (window, D3D11, gamepad, file log); games are data-driven
`nova::Game` classes. It is not a general engine and should not grow into one: add only what games need.

## Components

- `agent/xbox/kit/` — `include/nova/kit.h` (game API), `include/nova/sim.h` (headless test harness),
  `src/uwp_main.cpp` (platform host), `src/headless.cpp`, `src/font.h` (original 5×7 font), `shaders/*.hlsl`.
- `agent/xbox/games/first-contact/` — the proof of concept and the template for `nova-xbox init`.
- `agent/nova-xbox` — build tool (JSON output). Objects are cached by content hash in `/work/.cache/nova-xbox`
  (the agent's builds); NOVA's verification builds with a fresh cache because the agent can write the shared one.
- `agent/Dockerfile` — `AGENT_XBOX=1` (default) installs llvm-mingw (pinned release + SHA-256, trimmed to x64,
  ~380 MB disk), `glslang-tools`, openappx in `/opt/nova-xbox`.
- `agent/runner.py` — `xbox_facts` in `/tasks/{id}/verify`; `GET /tasks/{id}/xbox-package`.
- `autopilot/app/xbox.py` — signing certificate, build store (`data/xbox/builds`, last 30 per game), jobs, relay API,
  diagnostics, delivery states. `quality.py` — Xbox checks. `workflow.json` — class `xbox_game`.
- `agent/skills/nova-xbox-game` — game-development rules (controller-first, TV safe area, tests, claims).
- UI: Settings → **Xbox console** (`views/XboxView.tsx`); request Overview → **Xbox** card (`views/agent/XboxParts.tsx`).
- `autopilot/app/static/xbox-relay/` — relay (`nova_xbox_relay.py`), setup (`xbox-relay.ps1`), README; downloaded
  as a zip from the Xbox console page (owner login).

## Delivery states (never inferred from one another)

| State | Set by | Meaning |
| --- | --- | --- |
| Implementation complete | NOVA verification | the request's checklist and checks were verified |
| Native build complete | NOVA's build | compiled and linked for x64 UWP |
| Package validated | controller | signed; signature digests and publisher re-checked by openappx |
| Ready for deployment | controller | signed package in the build store |
| Deployed | relay | the console installed it and lists the package |
| Launched | relay | Device Portal accepted the start **and** a process of the package was seen running (plus a screenshot) |
| Hardware verified | **owner only** | the owner saw it play on the TV (requires Launched) |
| Owner accepted | **owner only** | the owner accepts this build |

## Security

- The console's Device Portal is never exposed: the relay connects **out** to NOVA (HTTPS) and to the console on the LAN.
  NOVA refuses a console address that is not a private IP.
- Device Portal username/password are typed only on the relay PC and stored with Windows DPAPI (current user). They
  never reach NOVA, prompts, logs, the browser or reports. Relay logs are redacted before NOVA stores them.
- The relay pins the Device Portal certificate (SHA-256) and checks it **before** sending credentials; it checks the
  console's machine name before every job (DHCP may move the address); it verifies the SHA-256 of every package and
  the thumbprint of the certificate NOVA serves.
- **Unattended operation (relay 1.1.0; on the owner's console the certificate changed twice, after restarts).**
  When the Device Portal presents a new certificate, or the console stops answering at its address (DHCP), the relay
  accepts the new certificate or finds the console on the home /24 (port 11443, at most every 10 min) only if the
  device proves it is the paired console: the certificate's issuer is "Microsoft Windows Web Management … (<name>)"
  with the machine name recorded at pairing **and** the Device Portal reports that machine name. This automatic path
  exists only when **no Device Portal password is stored** (the owner's choice: authentication off, nothing secret can
  leak); with a password stored, a new certificate still needs `repin` on the PC. NOVA follows the console to a new
  address only when the relay reports the identity as proven, and records each change in the activity log.
  Known limit: someone on the home network could imitate the issuer name and machine name; the owner accepted that
  risk by turning Device Portal authentication off.
- The relay updates itself from the NOVA it is paired with (poll offers version + SHA-256; the script is downloaded
  with the relay token over HTTPS, checked against the SHA-256 and compiled before it replaces itself; the previous
  copy is kept as `.bak`). One copy runs at a time (lock file); Windows restarts it if it stops (scheduled task with
  restart on failure). The PC must stay on and signed in, with sleep disabled.
- Relay authentication: one-time pairing code (15 min, 10 wrong guesses burn it) → a random relay token stored hashed;
  revocable in the UI. Relay endpoints do not accept the dashboard cookie (no CSRF surface); owner endpoints use the
  session + `X-Vellur-Request` header like the rest of the dashboard.
- The signing key is generated per installation in the controller's data volume (`data/xbox/signing`, mode 600). The
  agent container never sees it.
- The relay has no uninstall code, never touches saved data, never changes console settings or modes. Jobs run once;
  a job without a result expires (15 min after claim; 24 h if never picked up) and is not retried. Builds are kept.

## Owner actions (in order)

1. Approve and install this NOVA version (Activity → NOVA version). The installer rebuilds the agent image itself
   (`vac agent enable`; `AGENT_XBOX=1` is the default; ~380 MB more disk, no RAM until a game compiles). If it was
   skipped for lack of RAM, run `sudo vac agent enable` later.
2. On the Xbox: Developer Mode is already active; in **Dev Home → Remote Access**, keep Device Portal on with
   authentication, note the address (now `192.168.1.134:11443`).
3. NOVA → Settings → Xbox console: save the address. Download the relay; on a Windows PC at home run `xbox-relay.ps1`,
   pair with the code, type the Device Portal login there.
4. Create a request of type **Xbox game** (or ask NOVA to build FIRST CONTACT from the template), wait for the
   verification, then **Deploy** and **Launch** from the request's Xbox card. In Dev Home you may set the app's type to
   **Game** (View details → App type) to give it game resources instead of app limits.
5. Play with the controller and press **It works on my Xbox** (or **It does not work**, with a note).

The relay PC must be on (signed in, sleep disabled) while deploying; after the first setup it needs no visits: new
certificates, a new console address and new relay versions are handled by the relay itself. Retail Mode or a console that is off shows as "Console unreachable"; NOVA never
switches modes. No paid infrastructure, no Partner Center account and no licence acceptance are needed for this path.

## Platform restrictions

- Developer Mode UWP apps get the **app** resource budget by default; Dev Home can mark a sideloaded app as a Game.
- Xbox Live services, achievements and the GDK are not available to Developer Mode UWP sideloads without Microsoft's
  programmes; NOVA does not bypass that.
- The kit uses Direct3D 11 (feature level 10_0–11_1) and HLSL compiled at start-up; textures, meshes from files and
  audio are not in the kit yet (games must say so rather than fake them).
- Dev certificates are valid for one year: after that, create a new one (Settings → Xbox console) and deploy once
  (the relay trusts it again).

## Resources (measured in the development container, 4 vCPU)

| Step | Time | Peak memory |
| --- | --- | --- |
| Native build, cold cache (kit + game) | 2.4 s | 181 MB |
| Native build, warm cache | 0.5 s | 45 MB |
| Headless gameplay tests | 1.8 s | 122 MB |
| Signing in the controller | 0.1 s | 36 MB |
| FIRST CONTACT package | 124 KiB (.msix), 274 KiB exe | — |

The VPS footprint is disk only (toolchain in the agent image); nothing runs while no Xbox request is being built.
The controller gains `openappx[sign]` (with `cryptography`) in its image.

## Install / rollback

- Install: approve the release in Activity → NOVA version. The installer copies `agent/nova-xbox`, `agent/xbox/` and the
  skill, and `vac agent enable` (run by the installer) rebuilds the agent image with the toolchain (`docker compose build
  agent`; ~380 MB more disk). By hand: `sudo vac agent enable`. The controller migrates additively (three new tables)
  and installs `openappx[sign]` in its image. If the toolchain download fails, the image still builds and Xbox requests
  show "toolchain unavailable" instead of a build.
- Rollback: approve the previous NOVA version. Xbox tables and `data/xbox/` stay unused. To remove what is on the
  console: uninstall the game yourself in Dev Home (NOVA never uninstalls). To stop the relay:
  `Unregister-ScheduledTask -TaskName 'NOVA Xbox relay'`, delete `%LOCALAPPDATA%\NOVA\xbox-relay`, revoke it in NOVA.
- Fallback if the mingw build does not start on the console: the Microsoft SDK path (nixbox/uwp-crossbuild). It needs
  the owner to accept Microsoft's SDK licence explicitly; NOVA will ask, never accept it itself.
