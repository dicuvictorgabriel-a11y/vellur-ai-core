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
           "unity_play", "unity_stop", "unity_screenshot", "unity_try", "unity_back", "unity_checkpoint")
REPO_RE = re.compile(r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$")
BRANCH_RE = re.compile(r"^(?!.*\.\.)(?!/)[A-Za-z0-9._/-]{1,120}(?<!/)$")
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
MAX_TEXT = 6000
TIMEOUTS = {"git": 900, "launch": 1800, "compile": 900, "tests": 1800, "short": 120}


class HostError(Exception):
    pass


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())     # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001 — not Windows
        return hasattr(os, "geteuid") and os.geteuid() == 0


class UnityHost:
    def __init__(self, cfg: dict, run=None):
        self.cfg = cfg.get("unity_host") or {}
        self._run = run or subprocess.run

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
        try:
            r = self._cmd(["uloop", "-v"], None, TIMEOUTS["short"])
            out["uloop"] = (r["out"].splitlines() or [""])[0][:40] if r["code"] == 0 else ""
        except HostError:
            out["uloop"] = ""
        for repo in (self.cfg.get("projects") or [])[:20]:
            try:
                d = self.checkout(repo)
            except HostError:
                continue
            info = {"present": (d / "ProjectSettings" / "ProjectVersion.txt").is_file(),
                    "library": (d / "Library").is_dir()}
            if info["present"] and out["uloop"]:
                st = self._uloop(d, ["status"], TIMEOUTS["short"])
                info["editor"] = (st.get("json") or {}).get("State") or ("Ready" if st["code"] == 0 else "NotRunning")
            out["projects"][repo] = info
        return out

    # ── processes ─────────────────────────────────────────────────────────────────────────────────────────────────
    def _cmd(self, argv: list, cwd, timeout: int) -> dict:
        env = dict(os.environ, ULOOP_DISABLE_SELF_UPDATE="1", GIT_TERMINAL_PROMPT="0")
        t0 = time.time()
        try:
            p = self._run(argv, cwd=str(cwd) if cwd else None, capture_output=True, text=True, timeout=timeout, env=env)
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

    def _open(self, d: Path, p: dict, branch: str) -> dict:
        self._need(d)
        warm = (d / "Library").is_dir()
        r = self._uloop(d, ["launch"], TIMEOUTS["launch"])
        ok = r["code"] == 0
        return {"ok": ok, "detail": (f"Unity Editor ready ({'warm' if warm else 'cold'} cache, {r['seconds']:.0f} s)" if ok
                                     else "Unity did not open: " + (r["err"] or r["out"]).strip()[-400:]),
                "unity": {"seconds": r["seconds"], "cache": "warm" if warm else "cold"}}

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

    def _screenshot(self, d: Path, p: dict, branch: str) -> dict:
        self._need(d)
        r = self._uloop(d, ["screenshot", "--window-name", "Game", "--capture-mode", "rendering"], TIMEOUTS["short"])
        j = r.get("json") if isinstance(r.get("json"), dict) else {}
        paths = [str(x) for x in (j.get("ScreenshotPaths") or j.get("Paths") or [j.get("ScreenshotPath") or j.get("Path") or ""]) if x]
        if not paths:
            paths = re.findall(r"[^\s\"']+\.png", r["out"])
        for s in paths:
            f = (d / s).resolve() if not Path(s).is_absolute() else Path(s).resolve()
            if d in f.parents and f.is_file() and f.stat().st_size <= 6_000_000:
                return {"ok": True, "detail": "Game view", "screenshot": base64.b64encode(f.read_bytes()).decode()}
        return {"ok": False, "detail": "no screenshot: " + (r["err"] or r["out"]).strip()[-300:]}

    def _try(self, d: Path, p: dict, branch: str) -> dict:
        """Check out a change NOVA pushed after the owner approved it (detached, the branch itself is untouched), then
        compile. `unity_back` returns to the branch."""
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
        synced = round(time.time() - t0, 1)
        res = self._compile_result(self._uloop(d, ["compile"], TIMEOUTS["compile"]))
        res["unity"].update(sync_seconds=synced, sha=sha)
        res["detail"] = f"change {sha[:10]} on this PC: " + res["detail"]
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
