"""NOVA Game Studio: Unity development host on the owner's PC (docs/GAME-STUDIO.md, "Native development host").

Optional part of the home relay. It drives the Unity Editor the owner installed, through Unity CLI Loop (`uloop`, MIT,
pinned by the owner's install; named pipe, no network port), on project checkouts kept in ONE folder the owner chose.
Unity's Library cache stays in each checkout, so reopening a project is warm.

Trust policy (fails closed):
* Off until the owner runs `nova_xbox_relay.py unity-setup --root <folder>`; refused when the relay runs as administrator.
* Fixed actions only (ACTIONS below). Every command line is built here from fixed words; NOVA's parameters are
  validated (repository and branch names, sha) and never reach a shell. `execute-dynamic-code` is never called.
* Paths never leave the chosen folder. Git uses the owner's own credentials on this PC; NOVA never sends any.
* Agent changes arrive only as a commit NOVA pushed to `nova-dev/...` after the owner approved them in NOVA; the job
  carries that commit's sha and the checkout must be clean, so the owner's own unsaved edits are never overwritten.

Live Director (docs/GAME-STUDIO.md, "Live Director"): captures of the real Game and Scene views (`uloop screenshot`),
short Play Mode recordings (`uloop record-video`), and the playable scene opened automatically: before Unity starts,
the scene is written to Library/LastSceneManagerSetup.txt (Unity's own "reopen the last scenes" file, untracked).

Live values: while the owner plays in the Editor, the NOVA kit's NovaEditorLink exchanges JSON files with this module in
Library/NovaLive (inbox → outbox; no network). Its state.json tells that the game is being played: then nothing here
checks out, compiles, starts or stops anything, so the owner's game is never interrupted.

Simple controls: Start game = open Unity on the playable scene if needed (`uloop launch` also brings it to the front),
then Play (optionally filling the screen, through the link's play.json). Close Unity = Stop, then ask Unity to close
like its own window button (`taskkill /PID <Unity's pid>` without /F, the pid read from Library/EditorInstance.json and
checked to be Unity.exe), so Unity still asks to save unsaved changes.

Agent playtests (docs/GAME-STUDIO.md, "Agent playtests"): an approved nova-dev/... commit is checked out like "try",
compiled, and its EditMode/PlayMode tests run in the real Editor (`uloop run-tests`, regex/class filters only). The NOVA
kit's NovaMetrics and NovaPlaytest write Library/NovaPlaytest/metrics.json and shots/*.png (cleared before each run);
both come back to NOVA, size-capped, with the Console's errors.
"""
from __future__ import annotations

import base64
import ctypes
import fnmatch
import json
import os
import re
import subprocess
import time
from pathlib import Path

ACTIONS = ("unity_status", "unity_checkout", "unity_open", "unity_compile", "unity_logs", "unity_tests",
           "unity_play", "unity_stop", "unity_screenshot", "unity_try", "unity_back", "unity_checkpoint",
           "unity_capture", "unity_record", "unity_scene", "unity_live", "unity_start", "unity_close", "unity_playtest")
LIVE_CMDS = ("hello", "hierarchy", "inspect", "tunables", "set", "transform", "active", "report")
LIVE_FRESH_S = 4.0           # state.json is rewritten every second while Play Mode runs
REPO_RE = re.compile(r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$")
BRANCH_RE = re.compile(r"^(?!.*\.\.)(?!/)[A-Za-z0-9._/-]{1,120}(?<!/)$")
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
SCENE_RE = re.compile(r"^Assets/(?!.*\.\.)[A-Za-z0-9 _./()+-]{1,200}\.unity$")
VIEWS = {"game": "Game", "scene": "Scene"}
MAX_PNG = 4 * 1024 * 1024           # NOVA keeps captures up to 4 MiB
MAX_VIDEO = 10 * 1024 * 1024        # and recordings up to 10 MiB
MAX_TEXT = 6000
PLAYTEST_DIR = ("Library", "NovaPlaytest")
MAX_PT_SHOTS = 6
MAX_PT_PNG = 2 * 1024 * 1024
MAX_METRICS = 256 * 1024
SHOT_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")
FILTER_TYPES = ("all", "regex", "class", "exact", "assembly")
FILTER_RE = re.compile(r"^[A-Za-z0-9_.*^$|()\[\]+?\\ -]{1,200}$")
TIMEOUTS = {"git": 900, "launch": 1800, "compile": 900, "tests": 1800, "short": 120}


def build_scenes(d: Path) -> list:
    """Enabled scenes of File → Build Profiles (ProjectSettings/EditorBuildSettings.asset), in build order."""
    try:
        text = (d / "ProjectSettings" / "EditorBuildSettings.asset").read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return []
    out = []
    for en, path in re.findall(r"enabled:\s*(\d)\s*\n\s*path:\s*([^\n]+?)\s*\n", text + "\n"):
        if en == "1" and SCENE_RE.match(path) and path not in out:
            out.append(path)
    return out[:30]


def live_dir(d: Path) -> Path:
    return d / "Library" / "NovaLive"


def link_alive(d: Path) -> bool:
    """The NOVA kit's Editor link reported Play Mode within the last few seconds."""
    try:
        return time.time() - (live_dir(d) / "state.json").stat().st_mtime < LIVE_FRESH_S
    except OSError:
        return False


def is_playing(d: Path) -> bool:
    """Play Mode is on: the NOVA link says so, or Unity's own scene backup exists (Temp/__Backupscenes exists only
    while Play Mode runs) for projects without the link."""
    return link_alive(d) or (d / "Temp" / "__Backupscenes").is_dir()


def has_library(d: Path) -> bool:
    """Unity imported the project here before (its asset databases exist), so opening it is warm."""
    return any((d / "Library" / x).exists() for x in ("ArtifactDB", "SourceAssetDB", "PackageCache"))


class HostError(Exception):
    pass


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())     # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001 — not Windows
        return hasattr(os, "geteuid") and os.geteuid() == 0



def hidden_window() -> dict:
    """The relay runs windowless (pythonw); every console program it starts (uloop/node, git) would otherwise open its
    own cmd window — with fast polling a new window every few seconds made the owner's PC unusable (2026-12-07).
    CREATE_NO_WINDOW gives the child, and the processes it starts, a hidden console instead."""
    if os.name != "nt":
        return {}
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 0                                  # SW_HIDE
    return {"creationflags": subprocess.CREATE_NO_WINDOW, "startupinfo": si}

class UnityHost:
    def __init__(self, cfg: dict, run=None):
        self.cfg = cfg.get("unity_host") or {}
        self._run = run or subprocess.run
        self._sleep = time.sleep
        self._cache: dict = {}

    # ── configuration and status ──────────────────────────────────────────────────────────────────────────────────
    @property
    def enabled(self) -> bool:
        return bool(self.cfg.get("enabled") and self.cfg.get("root"))

    def root(self) -> Path:
        return Path(self.cfg["root"]).resolve()

    def checkout(self, repo: str) -> Path:
        if not REPO_RE.match(repo or ""):
            raise HostError("bad repository name")
        p = (self.root() / repo.replace("/", "__")).resolve()
        if self.root() not in p.parents:
            raise HostError("checkout outside the Unity host folder")
        return p

    def refusal(self) -> str:
        if not self.enabled:
            return "the Unity development host is off on this PC (run: nova_xbox_relay.py unity-setup --root <folder>)"
        if is_admin() and not os.environ.get("NOVA_UNITY_HOST_ALLOW_ADMIN"):
            return "the relay runs as administrator: run it as a standard Windows user to use the Unity host"
        return ""

    def status(self) -> dict:
        """Heartbeat facts (no paths beyond the folder name, no output text)."""
        if not self.enabled:
            return {"enabled": False}
        out = {"enabled": True, "refusal": self.refusal(), "root": self.root().name, "uloop": "", "projects": {}}
        out["uloop"] = self._cached("uloop", 300, self._uloop_version)
        for repo in (self.cfg.get("projects") or [])[:20]:
            try:
                d = self.checkout(repo)
            except HostError:
                continue
            info = {"present": (d / "ProjectSettings" / "ProjectVersion.txt").is_file(),
                    "library": has_library(d), "scenes": build_scenes(d)[:20],
                    "playing": is_playing(d), "link": link_alive(d)}
            if info["present"] and out["uloop"]:
                info["editor"] = self._cached("editor:" + repo, 15, lambda d=d: self._editor_state(d))
            out["projects"][repo] = info
        return out

    def _cached(self, key: str, ttl: float, f):
        """The relay polls every few seconds during a live session: uloop is asked at most every `ttl` seconds."""
        hit = self._cache.get(key)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
        v = f()
        self._cache[key] = (time.time(), v)
        return v

    def _uloop_version(self) -> str:
        try:
            r = self._cmd(["uloop", "-v"], None, TIMEOUTS["short"])
        except HostError:
            return ""
        return (r["out"].splitlines() or [""])[0][:40] if r["code"] == 0 else ""

    def _editor_state(self, d: Path) -> str:
        st = self._uloop(d, ["status"], TIMEOUTS["short"])
        return (st.get("json") or {}).get("State") or ("Ready" if st["code"] == 0 else "NotRunning")

    # ── processes ─────────────────────────────────────────────────────────────────────────────────────────────────
    def _cmd(self, argv: list, cwd, timeout: int) -> dict:
        env = dict(os.environ, ULOOP_DISABLE_SELF_UPDATE="1", GIT_TERMINAL_PROMPT="0")
        t0 = time.time()
        try:
            p = self._run(argv, cwd=str(cwd) if cwd else None, capture_output=True, text=True, timeout=timeout, env=env,
                          **hidden_window())
        except FileNotFoundError:
            raise HostError(f"{argv[0]} is not installed on this PC")
        except subprocess.TimeoutExpired:
            raise HostError(f"{argv[0]} {argv[1] if len(argv) > 1 else ''} did not finish within {timeout} s")
        return {"code": p.returncode, "out": (p.stdout or "")[-200_000:], "err": (p.stderr or "")[-MAX_TEXT:],
                "seconds": round(time.time() - t0, 2)}

    def _uloop(self, d: Path, args: list, timeout: int) -> dict:
        r = self._cmd(["uloop", *args], d, timeout)
        try:
            r["json"] = json.loads(r["out"]) if r["out"].strip().startswith(("{", "[")) else None
        except ValueError:
            r["json"] = None
        return r

    def _git(self, d: Path, args: list, timeout: int = TIMEOUTS["git"]) -> dict:
        r = self._cmd(["git", *args], d, timeout)
        if r["code"] != 0:
            raise HostError(f"git {args[0]} failed: {(r['err'] or r['out']).strip()[-400:]}")
        return r

    def _dirty(self, d: Path) -> list:
        out = self._git(d, ["status", "--porcelain", "--untracked-files=all"])["out"]
        return [ln[3:].strip().strip('"') for ln in out.splitlines() if ln.strip()]

    # ── actions ───────────────────────────────────────────────────────────────────────────────────────────────────
    def run(self, action: str, p: dict) -> dict:
        if action not in ACTIONS:
            return {"ok": False, "detail": f"unknown Unity host action {action}"}
        why = self.refusal()
        if why:
            return {"ok": False, "detail": why}
        try:
            if action == "unity_status":
                return {"ok": True, "detail": "Unity host answered", "unity": self.status()}
            d = self.checkout(str(p.get("repo") or ""))
            branch = str(p.get("branch") or "")
            if branch and not BRANCH_RE.match(branch):
                raise HostError("bad branch name")
            if action in ("unity_checkout", "unity_compile", "unity_tests", "unity_try", "unity_back", "unity_scene",
                          "unity_playtest") and is_playing(d):
                self._cache.pop("editor:" + str(p.get("repo")), None)
                return {"ok": False, "playing": True, "unity": {"playing": True},
                        "detail": "the game is being played in Unity right now: nothing was changed (stop the game, then try again)"}
            return getattr(self, "_" + action[len("unity_"):])(d, p, branch)
        except HostError as e:
            return {"ok": False, "detail": str(e)[:600]}

    def _checkout(self, d: Path, p: dict, branch: str) -> dict:
        t0 = time.time()
        if not (d / ".git").is_dir():
            d.parent.mkdir(parents=True, exist_ok=True)
            self._git(d.parent, ["clone", "--branch", branch or "main", f"https://github.com/{p['repo']}.git", d.name])
            self._remember(p["repo"])
            return {"ok": True, "detail": f"cloned {p['repo']} ({branch or 'main'})", "unity": {"seconds": round(time.time() - t0, 1),
                                                                                                 "cloned": True}}
        dirty = self._dirty(d)
        if dirty:
            return {"ok": False, "detail": f"{len(dirty)} unsaved change(s) in the checkout: save a checkpoint first",
                    "unity": {"changed": dirty[:50]}}
        self._git(d, ["fetch", "origin", branch])
        self._git(d, ["checkout", branch])
        self._git(d, ["merge", "--ff-only", f"origin/{branch}"])
        self._remember(p["repo"])
        head = self._git(d, ["rev-parse", "HEAD"])["out"].strip()
        return {"ok": True, "detail": f"up to date with {branch} ({head[:10]})", "unity": {"head": head,
                                                                                          "seconds": round(time.time() - t0, 1)}}

    def _remember(self, repo: str) -> None:
        ps = self.cfg.setdefault("projects", [])
        if repo not in ps:
            ps.append(repo)
            self.cfg["_dirty"] = True

    def _need(self, d: Path) -> None:
        if not (d / "ProjectSettings" / "ProjectVersion.txt").is_file():
            raise HostError("the project is not on this PC yet: use Get project first")

    def scene_for(self, d: Path, p: dict) -> str:
        """The scene to play: the one the owner chose in NOVA when it exists here, else the first enabled build scene."""
        want = str(p.get("scene") or "")
        if want and SCENE_RE.match(want) and (d / want).is_file():
            return want
        return next((s for s in build_scenes(d) if (d / s).is_file()), "")

    @staticmethod
    def _remember_scene(d: Path, scene: str) -> None:
        """Unity reopens the scenes listed in this file when the project opens (it rewrites it when it closes)."""
        (d / "Library").mkdir(exist_ok=True)
        (d / "Library" / "LastSceneManagerSetup.txt").write_text(
            f"sceneSetups:\n- path: {scene}\n  isLoaded: 1\n  isActive: 1\n  isSubScene: 0\n", encoding="utf-8")

    def _editor_running(self, d: Path) -> bool:
        st = self._uloop(d, ["status"], TIMEOUTS["short"])
        state = (st.get("json") or {}).get("State") or ("Ready" if st["code"] == 0 else "NotRunning")
        return state not in ("NotRunning", "ServerUnavailable", "Unreachable")

    def _open(self, d: Path, p: dict, branch: str) -> dict:
        self._need(d)
        warm = has_library(d)
        scene = self.scene_for(d, p)
        running = self._editor_running(d)
        if scene and not running:
            self._remember_scene(d, scene)
        r = self._uloop(d, ["launch"], TIMEOUTS["launch"])
        ok = r["code"] == 0
        where = f"; scene {scene}" if scene and not running else ("; already open (use Load playable scene to switch)" if running else "")
        return {"ok": ok, "detail": (f"Unity Editor ready ({'warm' if warm else 'cold'} cache, {r['seconds']:.0f} s){where}" if ok
                                     else "Unity did not open: " + (r["err"] or r["out"]).strip()[-400:]),
                "unity": {"seconds": r["seconds"], "cache": "warm" if warm else "cold", "scene": scene}}

    def _scene(self, d: Path, p: dict, branch: str) -> dict:
        """Restart the Editor on the playable scene (Unity asks to save unsaved scene changes before it closes)."""
        self._need(d)
        scene = self.scene_for(d, p)
        if not scene:
            return {"ok": False, "detail": "no playable scene: add one to File → Build Profiles or choose one in NOVA"}
        self._remember_scene(d, scene)
        r = self._uloop(d, ["launch", "-r"], TIMEOUTS["launch"])
        ok = r["code"] == 0
        return {"ok": ok, "detail": f"Unity reopened on {scene} ({r['seconds']:.0f} s)" if ok else
                "Unity did not reopen: " + (r["err"] or r["out"]).strip()[-400:], "unity": {"seconds": r["seconds"], "scene": scene}}

    def _compile(self, d: Path, p: dict, branch: str) -> dict:
        self._need(d)
        r = self._uloop(d, ["compile"], TIMEOUTS["compile"])
        return self._compile_result(r)

    @staticmethod
    def _compile_result(r: dict) -> dict:
        j = r.get("json") if isinstance(r.get("json"), dict) else {}
        msgs = []
        for key, sev in (("Errors", "error"), ("Warnings", "warning")):
            for m in (j.get(key) or [])[:40]:
                if isinstance(m, dict):
                    msgs.append({"severity": sev, "file": str(m.get("File") or m.get("file") or "")[:200],
                                 "line": m.get("Line") or m.get("line"), "message": str(m.get("Message") or m.get("message") or "")[:300]})
                else:
                    msgs.append({"severity": sev, "message": str(m)[:300]})
        errors = [m for m in msgs if m["severity"] == "error"]
        ok = r["code"] == 0 and j.get("Success", True) is not False and not errors
        detail = (f"compiled in {r['seconds']:.1f} s, no errors" if ok else
                  f"{len(errors) or 'compile'} error(s) in {r['seconds']:.1f} s" if errors else
                  "compile failed: " + (r["err"] or r["out"]).strip()[-300:])
        return {"ok": ok, "detail": detail, "unity": {"seconds": r["seconds"], "messages": msgs[:60]}}

    def _logs(self, d: Path, p: dict, branch: str) -> dict:
        self._need(d)
        r = self._uloop(d, ["get-logs", "--log-type", "Error", "--max-count", "30"], TIMEOUTS["short"])
        return {"ok": r["code"] == 0, "detail": "latest Console errors", "log": (r["out"] or r["err"])[-MAX_TEXT:]}

    def _tests(self, d: Path, p: dict, branch: str) -> dict:
        self._need(d)
        r = self._uloop(d, ["run-tests", "--filter-type", "all", "--unsaved-changes", "fail"], TIMEOUTS["tests"])
        return {"ok": r["code"] == 0, "detail": f"tests {'passed' if r['code'] == 0 else 'failed'} ({r['seconds']:.0f} s)",
                "log": (r["out"] or r["err"])[-MAX_TEXT:], "unity": {"seconds": r["seconds"]}}

    def _play(self, d: Path, p: dict, branch: str) -> dict:
        self._need(d)
        r = self._uloop(d, ["control-play-mode", "--action", "Play"], TIMEOUTS["short"])
        return {"ok": r["code"] == 0, "detail": "Play Mode started" if r["code"] == 0 else (r["err"] or r["out"]).strip()[-300:]}

    def _stop(self, d: Path, p: dict, branch: str) -> dict:
        self._need(d)
        r = self._uloop(d, ["control-play-mode", "--action", "Stop"], TIMEOUTS["short"])
        return {"ok": r["code"] == 0, "detail": "Play Mode stopped" if r["code"] == 0 else (r["err"] or r["out"]).strip()[-300:]}

    def _start(self, d: Path, p: dict, branch: str) -> dict:
        self._need(d)
        self._cache.clear()
        if is_playing(d):
            return {"ok": True, "detail": "the game is already running on your PC", "unity": {"playing": True}}
        scene = self.scene_for(d, p)
        running = self._editor_running(d)
        if scene and not running:
            self._remember_scene(d, scene)
        r = self._uloop(d, ["launch"], TIMEOUTS["launch"])
        if r["code"] != 0:
            return {"ok": False, "detail": "Unity did not open: " + (r["err"] or r["out"]).strip()[-400:]}
        live_dir(d).mkdir(parents=True, exist_ok=True)
        (live_dir(d) / "play.json").write_text(json.dumps({"maximize": bool(p.get("maximize"))}), encoding="utf-8")
        for attempt in range(4):
            q = self._uloop(d, ["control-play-mode", "--action", "Play"], TIMEOUTS["short"])
            if q["code"] == 0:
                opened = "" if running else f" (Unity opened in {r['seconds']:.0f} s)"
                return {"ok": True, "detail": f"the game is starting on your PC{opened}",
                        "unity": {"opened": not running, "seconds": r["seconds"], "scene": scene}}
            self._sleep(5)
        (live_dir(d) / "play.json").unlink(missing_ok=True)
        return {"ok": False, "detail": "Unity is open but did not start the game (still compiling or a dialog is open on the "
                                       "PC): " + (q["err"] or q["out"]).strip()[-300:]}

    def _unity_pid(self, d: Path) -> int:
        try:
            pid = int(json.loads((d / "Library" / "EditorInstance.json").read_text(encoding="utf-8")).get("process_id") or 0)
        except (OSError, ValueError, AttributeError):
            return 0
        if pid <= 0:
            return 0
        r = self._cmd(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], None, TIMEOUTS["short"])
        return pid if "unity.exe" in r["out"].lower() else 0

    def _close(self, d: Path, p: dict, branch: str) -> dict:
        self._need(d)
        self._cache.clear()
        pid = self._unity_pid(d)
        if not pid:
            return {"ok": True, "detail": "Unity is already closed for this project"}
        if is_playing(d):
            self._uloop(d, ["control-play-mode", "--action", "Stop"], TIMEOUTS["short"])
            self._sleep(2)
        self._cmd(["taskkill", "/PID", str(pid)], None, TIMEOUTS["short"])
        for _ in range(30):
            if not self._unity_pid(d):
                return {"ok": True, "detail": "Unity closed"}
            self._sleep(1)
        return {"ok": False, "detail": "Unity is still open: it is probably asking on your PC whether to save changes (answer there)"}

    @staticmethod
    def _output_files(d: Path, r: dict, suffixes: tuple) -> list:
        """Files a uloop command says it wrote, confined to the checkout."""
        j = r.get("json") if isinstance(r.get("json"), dict) else {}
        named = []
        for k, v in j.items():
            if isinstance(v, str):
                named.append(v)
            elif isinstance(v, list):
                named += [x for x in v if isinstance(x, str)]
        named += re.findall(r"[^\s\"']+(?:" + "|".join(re.escape(s) for s in suffixes) + ")", r.get("out") or "")
        out = []
        for s in named:
            if not s.lower().endswith(suffixes):
                continue
            f = Path(s).resolve() if Path(s).is_absolute() else (d / s).resolve()
            if d in f.parents and f.is_file() and f not in out:
                out.append(f)
        return out

    def _shot(self, d: Path, view: str, playing: bool) -> dict:
        """One capture of the real Game or Scene view. The Game view is captured from its rendering in Play Mode
        (no Editor chrome), otherwise as the window."""
        tries = ([["--capture-mode", "rendering"]] if view == "game" and playing else []) + [[]]
        why = ""
        for extra in tries:
            r = self._uloop(d, ["screenshot", "--window-name", VIEWS[view], *extra], TIMEOUTS["short"])
            for f in self._output_files(d, r, (".png",)):
                data = f.read_bytes()
                if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) <= MAX_PNG:
                    return {"view": view, "png": base64.b64encode(data).decode()}
                why = "the capture is larger than 4 MB" if len(data) > MAX_PNG else "not a PNG"
            why = why or (r["err"] or r["out"]).strip()[-200:] or "no file"
        return {"view": view, "error": f"{VIEWS[view]} view: {why}"[:300]}

    def _shots(self, d: Path, views: list, playing: bool) -> dict:
        caps = [self._shot(d, v, playing) for v in views]
        good = [c for c in caps if c.get("png")]
        res = {"captures": good, "unity": {"views": [c["view"] for c in good]}}
        game = next((c for c in good if c["view"] == "game"), None)
        if game:
            res["screenshot"] = game["png"]          # older NOVA versions show this one
        res["errors"] = [c["error"] for c in caps if c.get("error")]
        return res

    def _screenshot(self, d: Path, p: dict, branch: str) -> dict:
        self._need(d)
        res = self._shots(d, ["game"], True)
        errs = res.pop("errors")
        return {"ok": bool(res["captures"]), "detail": "Game view" if res["captures"] else "no screenshot: " + "; ".join(errs), **res}

    def _views(self, p: dict) -> list:
        vs = [v for v in (p.get("views") or ["game", "scene"]) if v in VIEWS]
        return list(dict.fromkeys(vs)) or ["game"]

    def _capture(self, d: Path, p: dict, branch: str) -> dict:
        """Capture the views; with play=True enter Play Mode first, let the game run `settle` seconds, then stop again."""
        self._need(d)
        started = False
        playing = is_playing(d)
        if p.get("play") and not playing:
            r = self._uloop(d, ["control-play-mode", "--action", "Play"], TIMEOUTS["short"])
            started = r["code"] == 0
            if not started:
                return {"ok": False, "detail": "Play Mode did not start: " + (r["err"] or r["out"]).strip()[-300:]}
            self._sleep(max(0.0, min(20.0, float(p.get("settle") or 3))))
        try:
            res = self._shots(d, self._views(p), started or playing)
        finally:
            if started:
                self._uloop(d, ["control-play-mode", "--action", "Stop"], TIMEOUTS["short"])
        errs = res.pop("errors")
        n = len(res["captures"])
        detail = (f"captured {', '.join(res['unity']['views'])}" + (" in Play Mode" if started or playing else "")) if n else "no capture"
        if errs:
            detail += " (" + "; ".join(errs) + ")"
        return {"ok": n > 0, "detail": detail[:600], **res}

    def _record(self, d: Path, p: dict, branch: str) -> dict:
        """A short Play Mode recording of the Game view (uloop record-video: MP4 on Windows)."""
        self._need(d)
        secs = max(2.0, min(20.0, float(p.get("seconds") or 8)))
        t0 = time.time()
        playing = is_playing(d)          # the owner is playing: record that game, never start or stop it
        if not playing:
            r = self._uloop(d, ["control-play-mode", "--action", "Play"], TIMEOUTS["short"])
            if r["code"] != 0:
                return {"ok": False, "detail": "Play Mode did not start: " + (r["err"] or r["out"]).strip()[-300:]}
        try:
            self._sleep(0 if playing else 1.5)
            r = self._uloop(d, ["record-video", "--action", "start"], TIMEOUTS["short"])
            if r["code"] != 0:
                return {"ok": False, "detail": "recording did not start: " + (r["err"] or r["out"]).strip()[-300:]}
            self._sleep(secs)
            r = self._uloop(d, ["record-video", "--action", "stop"], TIMEOUTS["launch"])
        finally:
            if not playing:
                self._uloop(d, ["control-play-mode", "--action", "Stop"], TIMEOUTS["short"])
        files = self._output_files(d, r, (".mp4", ".webm"))
        vids = d / ".uloop" / "outputs" / "Videos"
        if not files and vids.is_dir():
            files = sorted((f for f in vids.iterdir() if f.suffix.lower() in (".mp4", ".webm") and f.stat().st_mtime >= t0 - 2),
                           key=lambda f: f.stat().st_mtime, reverse=True)
        if not files:
            return {"ok": False, "detail": "no recording: " + (r["err"] or r["out"]).strip()[-300:]}
        f = files[0]
        size = f.stat().st_size
        if size > MAX_VIDEO:
            return {"ok": False, "detail": f"the recording is {size / 1048576:.1f} MB; NOVA keeps up to 10 MB: record fewer seconds"}
        mime = "video/webm" if f.suffix.lower() == ".webm" else "video/mp4"
        return {"ok": True, "detail": f"recorded {secs:.0f} s of Play Mode ({size / 1048576:.1f} MB)",
                "video": {"mime": mime, "data": base64.b64encode(f.read_bytes()).decode()}, "unity": {"seconds": round(secs, 1)}}

    def _live(self, d: Path, p: dict, branch: str) -> dict:
        """Value commands for the game running in the Editor (NOVA kit link): written to Library/NovaLive/inbox, answered
        in outbox within a few seconds. Only the link's value commands; nothing is compiled or restarted."""
        self._need(d)
        cmds = p.get("cmds") if isinstance(p.get("cmds"), list) else []
        if not 1 <= len(cmds) <= 30:
            raise HostError("1 to 30 live commands")
        if not link_alive(d):
            return {"ok": False, "playing": is_playing(d),
                    "detail": "the game is not running in Unity with the NOVA link: press Play in Unity (the project needs the NOVA kit)"}
        inbox, outbox = live_dir(d) / "inbox", live_dir(d) / "outbox"
        inbox.mkdir(parents=True, exist_ok=True)
        outbox.mkdir(parents=True, exist_ok=True)
        base = f"n{int(time.time() * 1000)}"
        rids = []
        for i, c in enumerate(cmds):
            if not isinstance(c, dict) or c.get("cmd") not in LIVE_CMDS or not isinstance(c.get("args", []), list):
                raise HostError("live commands are limited to value changes")
            body = json.dumps({"cmd": c["cmd"], "args": c.get("args", [])})
            if len(body) > 60_000:
                raise HostError("a live command is too large")
            rid = f"{base}-{i:02d}"
            tmp = inbox / f"{rid}.tmp"
            tmp.write_text(body, encoding="utf-8")
            tmp.replace(inbox / f"{rid}.json")       # the link only reads complete .json files
            rids.append(rid)
        got: dict = {}
        deadline = time.time() + float(p.get("timeout") or 8)
        while len(got) < len(rids) and time.time() < deadline:
            for rid in rids:
                f = outbox / f"{rid}.json"
                if rid not in got and f.is_file():
                    try:
                        got[rid] = json.loads(f.read_text(encoding="utf-8"))
                        f.unlink()
                    except (OSError, ValueError):
                        pass
            if len(got) < len(rids):
                self._sleep(0.1)
        for rid in rids:                            # never leave unanswered commands for the next Play session
            (inbox / f"{rid}.json").unlink(missing_ok=True)
        replies = [got.get(rid) or {"ok": False, "error": "no answer from the game within a few seconds"} for rid in rids]
        ok = all(r.get("ok") for r in replies)
        return {"ok": ok, "detail": f"{sum(1 for r in replies if r.get('ok'))} of {len(rids)} live command(s) applied",
                "live": [{"ok": bool(r.get("ok")), "error": str(r.get("error") or "")[:300], "result": r.get("result")} for r in replies]}

    def _approved(self, d: Path, p: dict):
        """Check out the approved nova-dev/... commit (detached; the branch itself is untouched). Returns (sha, seconds)
        or a refusal dict when the owner has unsaved changes."""
        self._need(d)
        ref, sha = str(p.get("ref") or ""), str(p.get("sha") or "")
        if not ref.startswith("nova-dev/") or not BRANCH_RE.match(ref) or not SHA_RE.match(sha):
            raise HostError("only an approved nova-dev/... commit can be tried")
        dirty = self._dirty(d)
        if dirty:
            return {"ok": False, "detail": f"{len(dirty)} unsaved change(s) in the checkout: save a checkpoint first",
                    "unity": {"changed": dirty[:50]}}
        t0 = time.time()
        self._git(d, ["fetch", "origin", ref])
        got = self._git(d, ["rev-parse", "FETCH_HEAD"])["out"].strip()
        if got != sha:
            raise HostError("the fetched commit is not the one the owner approved; nothing changed")
        self._git(d, ["checkout", "--detach", sha])
        return sha, round(time.time() - t0, 1)

    def _try(self, d: Path, p: dict, branch: str) -> dict:
        """Check out a change NOVA pushed after the owner approved it, then compile. `unity_back` returns to the branch."""
        got = self._approved(d, p)
        if isinstance(got, dict):
            return got
        sha, synced = got
        res = self._compile_result(self._uloop(d, ["compile"], TIMEOUTS["compile"]))
        res["unity"].update(sync_seconds=synced, sha=sha)
        res["detail"] = f"change {sha[:10]} on this PC: " + res["detail"]
        if res["ok"] and p.get("capture"):          # Live Director: what the change looks like, straight after compiling
            cap = self._capture(d, {"views": p.get("views"), "play": True, "settle": p.get("settle")}, branch)
            res.update({k: cap[k] for k in ("captures", "screenshot") if k in cap})
            res["unity"]["views"] = (cap.get("unity") or {}).get("views", [])
            res["detail"] += "; " + cap["detail"]
        return res

    def _playtest(self, d: Path, p: dict, branch: str) -> dict:
        """The agent's change, compiled and tested in the real Editor: EditMode and/or PlayMode tests, then the kit's
        metrics and named captures. Nothing else runs; the filter only selects tests."""
        ftype = str(p.get("filter_type") or "all")
        fval = str(p.get("filter") or "")
        if ftype not in FILTER_TYPES or (ftype != "all" and not FILTER_RE.match(fval)):
            raise HostError("bad test filter")
        modes = [m for m in (p.get("modes") or ["EditMode", "PlayMode"]) if m in ("EditMode", "PlayMode")] or ["PlayMode"]
        tsec = int(max(60, min(1500, float(p.get("timeout") or 900))))
        got = self._approved(d, p)
        if isinstance(got, dict):
            return got
        sha, synced = got
        comp = self._compile_result(self._uloop(d, ["compile"], TIMEOUTS["compile"]))
        unity = {"sha": sha, "sync_seconds": synced, "messages": comp["unity"]["messages"]}
        if not comp["ok"]:
            return {"ok": False, "detail": f"change {sha[:10]}: " + comp["detail"] + "; no tests ran", "unity": unity}
        out = d.joinpath(*PLAYTEST_DIR)
        for f in (list((out / "shots").glob("*.png")) if (out / "shots").is_dir() else []) + [out / "metrics.json"]:
            f.unlink(missing_ok=True)
        self._uloop(d, ["clear-console"], TIMEOUTS["short"])
        tests, ok, parts = {}, True, []
        for mode in modes:
            args = ["run-tests", "--test-mode", mode, "--filter-type", ftype, "--unsaved-changes", "discard",
                    "--timeout-seconds", str(tsec)]
            if ftype != "all":
                args[5:5] = ["--filter-value", fval]
            r = self._uloop(d, args, tsec + 120)
            j = r.get("json") if isinstance(r.get("json"), dict) else {}
            t = {k: j.get(k) for k in ("Status", "TestCount", "PassedCount", "FailedCount", "SkippedCount", "InconclusiveCount")}
            t["Failed"] = [{"name": str(x.get("FullName") or "")[:200], "message": str(x.get("Message") or "")[:500],
                            "file": str(x.get("File") or "")[:200], "line": x.get("Line") if isinstance(x.get("Line"), int) else None}
                           for x in (j.get("FailedTests") or [])[:10] if isinstance(x, dict)]
            if not j:
                t["Status"] = "ExecutionFailed"
                t["Message"] = (r["err"] or r["out"]).strip()[-400:]
            passed = j.get("Success") is True or j.get("Status") == "NoTestsFound"
            ok = ok and passed and r["code"] in (0, 1) and bool(j)
            tests[mode] = t
            parts.append(f"{mode} {t.get('PassedCount') or 0}/{t.get('TestCount') or 0}" + ("" if passed else f" ({t.get('Status')})"))
        logs = self._uloop(d, ["get-logs", "--log-type", "Error", "--max-count", "20"], TIMEOUTS["short"])
        unity["tests"] = tests
        res = {"ok": ok, "detail": f"change {sha[:10]} tested on this PC: " + ", ".join(parts), "unity": unity,
               "log": (logs["out"] or "")[-6000:]}
        mf = out / "metrics.json"
        if mf.is_file() and mf.stat().st_size <= MAX_METRICS:
            try:
                res["metrics"] = json.loads(mf.read_text(encoding="utf-8"))
            except ValueError:
                res["detail"] += "; metrics.json is not valid JSON"
        shots, total = [], 0
        for f in sorted((out / "shots").glob("*.png"), key=lambda f: f.stat().st_mtime)[:MAX_PT_SHOTS] if (out / "shots").is_dir() else []:
            data = f.read_bytes()
            if SHOT_NAME_RE.match(f.stem) and data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) <= MAX_PT_PNG and total + len(data) <= 12 * 1024 * 1024:
                shots.append({"name": f.stem, "png": base64.b64encode(data).decode()})
                total += len(data)
        if shots:
            res["shots"] = shots
            res["detail"] += f"; {len(shots)} capture(s)"
        return res

    def _back(self, d: Path, p: dict, branch: str) -> dict:
        self._need(d)
        dirty = self._dirty(d)
        if dirty:
            return {"ok": False, "detail": f"{len(dirty)} unsaved change(s): save a checkpoint or discard them in Unity first"}
        self._git(d, ["checkout", branch])
        return {"ok": True, "detail": f"back on {branch}"}

    def _checkpoint(self, d: Path, p: dict, branch: str) -> dict:
        """Commit what the owner saved in the Editor and push it with the owner's own Git credentials. Protected paths
        (globs from NOVA's project protection) refuse the whole checkpoint."""
        self._need(d)
        cur = self._git(d, ["rev-parse", "--abbrev-ref", "HEAD"])["out"].strip()
        if cur != branch:
            return {"ok": False, "detail": f"the checkout is on {cur}, not {branch}: go back to the branch first"}
        changed = self._dirty(d)
        if not changed:
            return {"ok": True, "detail": "nothing to save: the Editor has no saved changes", "unity": {"changed": []}}
        globs = [str(g) for g in (p.get("protected") or [])][:200]
        hit = [f for f in changed if any(fnmatch.fnmatch(f, g) for g in globs)]
        if hit:
            return {"ok": False, "detail": f"{len(hit)} protected file(s) changed; nothing saved",
                    "unity": {"protected": hit[:50], "changed": changed[:100]}}
        msg = re.sub(r"[\r\n]+", " ", str(p.get("message") or "Game Studio checkpoint (native Editor)"))[:200]
        self._git(d, ["add", "-A"])
        self._git(d, ["-c", "user.name=NOVA Game Studio", "-c", "user.email=game-studio@nova.invalid", "commit", "-m", msg])
        self._git(d, ["push", "origin", f"HEAD:{branch}"])
        head = self._git(d, ["rev-parse", "HEAD"])["out"].strip()
        return {"ok": True, "detail": f"saved {len(changed)} file(s) as {head[:10]} on {branch}",
                "unity": {"head": head, "changed": changed[:100]}}
