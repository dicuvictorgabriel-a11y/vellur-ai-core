"""NOVA's Unity route for Xbox games (docs/UNITY.md).

Unity never runs on the VPS or in the agent container. A Unity game's repository carries the workflow that
`nova-unity` writes (.github/workflows/nova-unity.yml, game-ci, actions pinned by commit). This module drives it with
the GitHub token NOVA already holds:

  verify (after an agent run): push the task's changes to `nova-ci/web/task-<id>` → GitHub Actions runs Unity's
      EditMode/PlayMode tests and the WebGL build → NOVA reads the jobs, the test results and the compiler errors, hands
      the browser build to the agent workspace (nova-webcheck plays it; Live Game serves it) and records the facts the
      quality gate judges. Compiler errors go back to the agent in the correction run.
  build (the owner's "Build for Xbox"): the same on `nova-ci/xbox/task-<id>`, which also builds the Universal Windows
      Platform solution and packages it with msbuild on a Windows runner; NOVA re-signs the package with its own
      certificate (app/xbox.py) and the relay deploys it.

The Unity licence is the owner's (Unity Personal): NOVA never accepts it. The owner may store the licence file and the
Unity account once (write-only, like the GitHub token); NOVA then sets the repository secrets UNITY_LICENSE,
UNITY_EMAIL and UNITY_PASSWORD itself (GitHub's Actions secrets API, sealed with the repository's public key through
PyNaCl). Without them the workflow builds nothing and NOVA says so. GitHub Actions minutes are the owner's free quota;
NOVA never changes billing or spending limits.

Evidence stays separate: a passing CI run proves that Unity compiled, tested and exported the game on GitHub's
machines. The browser build says nothing about the console; a package says nothing about running on it.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import json
import re
import shutil
import time
import zipfile
from pathlib import Path
from typing import Optional

WORKFLOW = ".github/workflows/nova-unity.yml"
SECRETS = ("UNITY_LICENSE", "UNITY_EMAIL", "UNITY_PASSWORD")
CRED_KEY = "unity_credentials"
MAX_ARTIFACT = 512 * 1024 * 1024
MAX_WEB = 256 * 1024 * 1024
MAX_LOG = 16 * 1024 * 1024
MAX_TEST_XML = 20 * 1024 * 1024
START_TIMEOUT = 300                 # GitHub normally starts a pushed workflow within a minute
ERROR_LINE = re.compile(r"(error CS\d{4}:.*|\w[\w/ .-]*\.cs\(\d+,\d+\): error.*|BuildFailedException.*|"
                        r"Build Finished, Result: Failure.*|##\[error\].*|Scripts have compiler errors.*|"
                        r"error MSB\d{4}:.*|error C\d{4}:.*|Exception: .*|"
                        # infrastructure causes: without them the agent only saw "docker failed with exit code 125"
                        # and guessed (owner report 2026-12-07: it blamed disk space for a missing image)
                        r"docker: Error response from daemon:.*|No space left on device.*|"
                        r"\[Licensing::Module\] Error: (?!Access token is unavailable).*)")
TIMESTAMP = re.compile(r"^\d{4}-\d\d-\d\dT[\d:.]+Z\s+")
# Failures that are not the game's fault (docs/GAME-STUDIO.md, CI efficiency): retried once automatically, never sent
# to the agent as something to fix.
INFRA_LINE = re.compile(r"docker: Error response from daemon|No space left on device|manifest unknown|"
                        r"toomanyrequests|TLS handshake timeout|connection reset by peer|i/o timeout|"
                        r"The runner has received a shutdown signal|lost communication with the server|"
                        r"\[Licensing::Module\] Error: (?!Access token is unavailable)|"
                        r"Failed to (?:download|pull|resolve)|503 Service Unavailable|502 Bad Gateway", re.I)
CODE_LINE = re.compile(r"error CS\d{4}|\.cs\(\d+,\d+\): error|Scripts have compiler errors")
INFRA_STEPS = ("Set up job", "Free disk", "checkout", "Run actions/cache", "Upstream", "Initialize containers")
MAX_INFRA_RETRIES = 1


def classify(jobs: list, errors: list, tests: Optional[dict] = None) -> str:
    """Why a nova-unity run failed: "compile" (the agent's C#), "tests" (a test failed), "infrastructure" (Docker,
    disk, network, licence server, runner: not the game's fault) or "" (it did not fail / cannot tell)."""
    failed = [j for j in jobs if j.get("conclusion") in ("failure", "timed_out", "cancelled")]
    if not failed:
        return ""
    if any(CODE_LINE.search(e) for e in errors):
        return "compile"
    if any(INFRA_LINE.search(e) for e in errors):
        return "infrastructure"
    if (tests or {}).get("failed"):
        return "tests"
    steps = [st for j in failed for st in (j.get("failed_steps") or [])]
    if steps and all(any(k.lower() in st.lower() for k in INFRA_STEPS) for st in steps):
        return "infrastructure"
    if any(j.get("conclusion") in ("timed_out", "cancelled") for j in failed) and not errors:
        return "infrastructure"
    return ""


class UnityError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def licence_looks_valid(text: str) -> bool:
    """A Unity licence file (.ulf) is XML with a <License> element and DeveloperData (game-ci reads the serial there)."""
    t = (text or "").strip()
    return len(t) < 200_000 and "<License" in t and "</License>" in t and "DeveloperData" in t


class UnityCI:
    POLL_S = 30.0

    def __init__(self, agent):
        self.agent, self.db = agent, agent.db

    # ── the owner's Unity licence (write-only) ────────────────────────────────────────────────────────────────────
    def credentials(self) -> dict:
        return self.db.kv_get(CRED_KEY, {}) or {}

    def status(self) -> dict:
        c = self.credentials()
        email = str(c.get("email") or "")
        masked = (email[:2] + "…" + email[email.find("@"):]) if "@" in email else ""
        st = self.agent.ctrl.settings.get()
        return {"saved": bool(c), "email": masked, "updated": c.get("at"),
                "ci": bool(st.get("agent_unity_ci", True)), "minutes": int(st.get("agent_unity_ci_minutes", 60)),
                "secrets": {k[len("unity_secrets_"):]: v.get("at") for k, v in self._secret_records().items()}}

    def _secret_records(self) -> dict:
        try:
            rows = self.db.all("SELECT key, value FROM kv WHERE key LIKE 'unity_secrets_%'")
        except Exception:  # noqa: BLE001 — another storage layout: no records to show
            return {}
        out = {}
        for r in rows:
            try:
                out[r["key"]] = json.loads(r["value"])
            except (ValueError, TypeError):
                continue
        return out

    def save(self, licence: str, email: str, password: str) -> dict:
        licence, email = (licence or "").strip(), (email or "").strip()
        if not licence_looks_valid(licence):
            raise UnityError("invalid", "that is not a Unity licence file: paste the whole content of Unity_lic.ulf "
                             "(Unity Hub → Preferences → Licenses; Windows: C:\\ProgramData\\Unity\\Unity_lic.ulf)")
        if not re.fullmatch(r"[^@\s]{1,64}@[^@\s]{1,190}", email):
            raise UnityError("invalid", "the Unity account e-mail is not valid")
        if not password or len(password) > 200:
            raise UnityError("invalid", "the Unity account password is missing")
        self.db.kv_set(CRED_KEY, {"licence": licence, "email": email, "password": password, "at": time.time()})
        self.db.event("info", "unity", "Unity licence saved (write-only)")
        return self.status()

    def forget(self) -> dict:
        self.db.kv_set(CRED_KEY, {})
        self.db.event("info", "unity", "Unity licence removed from NOVA (repository secrets stay until removed on GitHub)")
        return self.status()

    def _digest(self) -> str:
        c = self.credentials()
        return hashlib.sha256(json.dumps([c.get("licence"), c.get("email"), c.get("password")]).encode()).hexdigest() if c else ""

    async def secrets(self, gh, repo: str) -> dict:
        """Make sure the repository has the licence secrets. With saved credentials NOVA writes them (once per
        credential change); without, it reports which are missing. Never raises: problems are returned."""
        c = self.credentials()
        rec_key = f"unity_secrets_{repo}"
        if c:
            if (self.db.kv_get(rec_key, {}) or {}).get("digest") == self._digest():
                return {"ready": True, "set_by_nova": True, "missing": []}
            try:
                from nacl import encoding, public   # PyNaCl (Apache-2.0): GitHub's documented sealed-box encryption
            except ImportError:
                return {"ready": False, "missing": list(SECRETS), "error": "PyNaCl is not installed on this server: add the "
                        "secrets on GitHub (Settings → Secrets and variables → Actions)"}
            try:
                key = (await gh._req("GET", f"/repos/{repo}/actions/secrets/public-key")).json()
                box = public.SealedBox(public.PublicKey(key["key"].encode(), encoding.Base64Encoder()))
                for name, value in zip(SECRETS, (c["licence"], c["email"], c["password"])):
                    sealed = base64.b64encode(box.encrypt(value.encode())).decode()
                    await gh._req("PUT", f"/repos/{repo}/actions/secrets/{name}", ok=(201, 204),
                                  json={"encrypted_value": sealed, "key_id": key["key_id"]})
            except Exception as e:  # noqa: BLE001 — AgentError from GitHub (permissions) or a malformed key
                msg = getattr(e, "message", str(e))
                return {"ready": False, "missing": list(SECRETS), "error": f"could not set the Unity secrets on {repo}: "
                        f"{msg[:200]} (a fine-grained GitHub token needs, for this repository: Secrets: Read and write, Actions: Read, "
                        "Workflows: Read and write, Contents: Read and write; edit the token on GitHub, NOVA keeps using it)"}
            self.db.kv_set(rec_key, {"digest": self._digest(), "at": time.time()})
            self.db.event("info", "unity", "Unity licence secrets set on the repository", repo=repo)
            return {"ready": True, "set_by_nova": True, "missing": []}
        try:
            names = {s["name"] for s in (await gh._req("GET", f"/repos/{repo}/actions/secrets?per_page=100")).json().get("secrets", [])}
        except Exception as e:  # noqa: BLE001 — no permission to list: the run itself will tell
            return {"ready": None, "missing": [], "error": f"could not list the repository secrets: {getattr(e, 'message', e)}"[:300]}
        missing = [s for s in SECRETS if s not in names]
        return {"ready": not missing, "set_by_nova": False, "missing": missing}

    # ── one CI run ────────────────────────────────────────────────────────────────────────────────────────────────
    async def run(self, tid: int, mode: str, wait_s: float) -> dict:
        """Push the task's changes to nova-ci/<mode>/task-<id>, wait for the nova-unity workflow and collect facts.
        Artifacts are saved under data/xbox/ci/<tid>/ (web.zip, package.*)."""
        from .agent import GitHub   # late import: agent.py imports this module
        t = self.agent.task(tid) or {}
        if not t.get("repo"):
            return {"ran": False, "reason": "the task has no GitHub repository: Unity games are built by GitHub Actions"}
        if not self.agent.github_token():
            return {"ran": False, "reason": "NOVA has no GitHub token (Agent → GitHub connection)"}
        gh = GitHub(self.agent.github_token(), self.agent.github_transport, timeout=120)
        repo, branch = t["repo"], f"nova-ci/{mode}/task-{tid}"
        sec = await self.secrets(gh, repo)
        if sec.get("ready") is False:
            return {"ran": False, "licence": "missing", "secrets": sec,
                    "reason": sec.get("error") or ("the repository has no Unity licence secrets (" + ", ".join(sec["missing"])
                                                   + "): save the Unity licence in Settings → Xbox console once, or add them on GitHub")}
        files, fetch = await self.agent.task_files(tid)
        if getattr(self.agent, "studio_guard", None):     # NOVA Game Studio: protected paths are never built or published
            self.agent.studio_guard(tid, [f["path"] for f in files])
        msg = f"NOVA {mode} build for task {tid} (docs/UNITY.md)"
        sha = await gh._commit(repo, await gh.head_sha(repo, t["base"]), files, msg, fetch)   # files uploaded once
        return await self.build_commit(gh, repo, branch, sha, mode, wait_s, str(tid), sec)

    async def run_ref(self, repo: str, source_branch: str, mode: str, wait_s: float, key: str) -> dict:
        """NOVA Game Studio (docs/GAME-STUDIO.md): build a project's branch as it is on GitHub, with no agent task. The
        branch head is pointed at nova-ci/<mode>/<key>; if that commit was already built, GitHub's finished run for it is
        reused (no minutes spent)."""
        from .agent import GitHub
        if not self.agent.github_token():
            return {"ran": False, "reason": "NOVA has no GitHub token (Agent → GitHub connection)"}
        gh = GitHub(self.agent.github_token(), self.agent.github_transport, timeout=120)
        try:
            sec = await self.secrets(gh, repo)
            if sec.get("ready") is False:
                return {"ran": False, "licence": "missing", "secrets": sec,
                        "reason": sec.get("error") or "the repository has no Unity licence secrets: save the Unity "
                                                      "licence in Settings → Xbox console once, or add them on GitHub"}
            sha = await gh.head_sha(repo, source_branch)
            return await self.build_commit(gh, repo, f"nova-ci/{mode}/{key}", sha, mode, wait_s, key, sec)
        finally:
            await gh.c.aclose()

    async def build_commit(self, gh, repo: str, branch: str, sha: str, mode: str, wait_s: float, key: str, sec: dict) -> dict:
        """Point the CI branch at a commit, wait for the nova-unity workflow and collect jobs, errors and artifacts into
        data/xbox/ci/<key>/."""
        try:
            await gh._req("PATCH", f"/repos/{repo}/git/refs/heads/{branch}", json={"sha": sha, "force": True})
        except Exception:  # noqa: BLE001 — the CI branch does not exist yet
            await gh._req("POST", f"/repos/{repo}/git/refs", json={"ref": f"refs/heads/{branch}", "sha": sha})
        started = time.time()
        facts: dict = {"ran": True, "mode": mode, "branch": branch, "commit": sha, "repo": repo, "secrets": sec}
        run = await self._wait(gh, repo, sha, started + wait_s)
        if not run:
            facts.update(ran=False, reason="GitHub Actions did not start the nova-unity workflow (are Actions enabled for "
                         "the repository, and is .github/workflows/nova-unity.yml in the commit?)")
            return facts
        facts.update(run_id=run["id"], url=run.get("html_url", ""), status=run.get("status"), conclusion=run.get("conclusion"),
                     minutes=round((time.time() - started) / 60, 1))
        if run.get("status") != "completed":
            facts.update(timed_out=True, reason=f"the GitHub Actions run did not finish within {int(wait_s // 60)} minutes")
            return facts
        retries = 0
        while True:
            jobs = (await gh._req("GET", f"/repos/{repo}/actions/runs/{run['id']}/jobs?per_page=50")).json().get("jobs", [])
            facts["jobs"] = [{"name": j.get("name"), "conclusion": j.get("conclusion"),
                              "failed_steps": [s.get("name") for s in (j.get("steps") or []) if s.get("conclusion") == "failure"][:5]}
                             for j in jobs]
            errors: list = []
            for j in jobs:
                if j.get("conclusion") == "failure" and len(errors) < 25:
                    errors += await self._errors(gh, repo, j["id"], 25 - len(errors))
            facts["errors"] = errors
            facts["failure"] = classify(facts["jobs"], errors)
            # One automatic re-run of the failed jobs for an infrastructure failure (same commit, no agent involved).
            if facts["failure"] != "infrastructure" or retries >= MAX_INFRA_RETRIES or time.time() >= started + wait_s:
                break
            retries += 1
            try:
                await gh._req("POST", f"/repos/{repo}/actions/runs/{run['id']}/rerun-failed-jobs")
            except Exception:  # noqa: BLE001 — a re-run GitHub refuses leaves the first result standing
                break
            await asyncio.sleep(self.POLL_S)
            run = await self._wait(gh, repo, sha, started + wait_s, rerun_of=run["id"]) or run
            facts.update(status=run.get("status"), conclusion=run.get("conclusion"), retried=retries,
                         minutes=round((time.time() - started) / 60, 1))
            if run.get("status") != "completed":
                facts.update(timed_out=True, reason=f"the GitHub Actions re-run did not finish within {int(wait_s // 60)} minutes")
                return facts
        by = {j["name"]: j for j in facts["jobs"]}
        if (by.get("licence") or {}).get("conclusion") == "success" and (by.get("test") or {}).get("conclusion") == "skipped":
            facts.update(licence="missing", reason="the workflow found no Unity licence secrets: nothing was built")
        if facts["failure"] == "infrastructure":
            facts.setdefault("reason", "GitHub Actions infrastructure failed (not the game's code)"
                             + (" twice" if retries else "") + ": " + (errors[0] if errors else "see the run"))
        arts = {a["name"]: a for a in (await gh._req("GET", f"/repos/{repo}/actions/runs/{run['id']}/artifacts?per_page=50"))
                .json().get("artifacts", []) if not a.get("expired")}
        d = Path(self.agent.ctrl.env.data_dir) / "xbox" / "ci" / key
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True, exist_ok=True)
        if "nova-tests" in arts:
            facts["tests"] = await self._tests(gh, arts["nova-tests"], d)
            if not facts.get("failure"):
                facts["failure"] = classify(facts["jobs"], facts["errors"], facts["tests"])
        if "nova-web" in arts:
            facts["web_zip"] = str(await self._download(gh, arts["nova-web"], d / "web.zip", MAX_WEB))
        if "nova-uwp" in arts:
            facts["uwp"] = await self._package(gh, arts["nova-uwp"], d)
        return facts

    async def _wait(self, gh, repo: str, sha: str, deadline: float, rerun_of: Optional[int] = None) -> Optional[dict]:
        seen: Optional[dict] = None
        first = time.time()
        while True:
            if rerun_of:     # a re-run keeps the run id; its attempt restarts as queued/in_progress
                runs = [(await gh._req("GET", f"/repos/{repo}/actions/runs/{rerun_of}")).json()]
            else:
                runs = (await gh._req("GET", f"/repos/{repo}/actions/runs?head_sha={sha}&per_page=20")).json().get("workflow_runs", [])
            mine = [r for r in runs if rerun_of or str(r.get("path", "")).startswith(WORKFLOW) or r.get("name") == "nova-unity"]
            if mine:
                seen = mine[0]
                if seen.get("status") == "completed":
                    return seen
            elif time.time() - first > START_TIMEOUT:
                return None
            if time.time() >= deadline:
                return seen
            await asyncio.sleep(self.POLL_S)

    async def _stream(self, gh, path: str, dest: Path, cap: int) -> Path:
        size = 0
        async with gh.c.stream("GET", path) as r:
            if r.status_code != 200:
                raise UnityError("download", f"GitHub answered {r.status_code} for an artifact")
            with open(dest, "wb") as f:
                async for chunk in r.aiter_bytes(1 << 20):
                    size += len(chunk)
                    if size > cap:
                        raise UnityError("too_large", f"the artifact is larger than {cap // 1048576} MB")
                    f.write(chunk)
        return dest

    async def _download(self, gh, art: dict, dest: Path, cap: int) -> Path:
        if int(art.get("size_in_bytes") or 0) > cap:
            raise UnityError("too_large", f"the artifact {art.get('name')} is larger than {cap // 1048576} MB")
        return await self._stream(gh, art["archive_download_url"], dest, cap)

    async def _errors(self, gh, repo: str, job_id: int, limit: int) -> list:
        """Compiler and build errors from a failed job's log (deduplicated, timestamps removed)."""
        try:
            text = b""
            async with gh.c.stream("GET", f"/repos/{repo}/actions/jobs/{job_id}/logs") as r:
                if r.status_code != 200:
                    return []
                async for chunk in r.aiter_bytes(1 << 20):
                    text += chunk
                    if len(text) > MAX_LOG:
                        break
        except Exception:  # noqa: BLE001 — logs are a convenience; the job conclusion is the fact
            return []
        out: list = []
        for line in text.decode("utf-8", "replace").splitlines():
            line = TIMESTAMP.sub("", line).strip()
            m = ERROR_LINE.search(line)
            if m and m.group(0)[:300] not in out:
                out.append(m.group(0)[:300])
                if len(out) >= limit:
                    break
        return out

    async def _tests(self, gh, art: dict, d: Path) -> dict:
        """NUnit results written by game-ci's test runner (editmode-results.xml, playmode-results.xml)."""
        import xml.etree.ElementTree as ET
        res = {"ran": False, "ok": False, "passed": 0, "failed": 0, "total": 0, "modes": [], "failures": []}
        try:
            z = zipfile.ZipFile(await self._download(gh, art, d / "tests.zip", 64 * 1024 * 1024))
        except (UnityError, zipfile.BadZipFile) as e:
            res["error"] = getattr(e, "message", str(e))
            return res
        for m in z.infolist():
            if not m.filename.endswith(".xml") or m.file_size > MAX_TEST_XML:
                continue
            try:
                root = ET.fromstring(z.read(m))
            except ET.ParseError:
                continue
            if root.tag != "test-run":
                continue
            res["ran"] = True
            res["modes"].append(m.filename.rsplit("/", 1)[-1].replace("-results.xml", ""))
            for k in ("passed", "failed", "total"):
                res[k] += int(root.get(k) or 0)
            for case in root.iter("test-case"):
                if case.get("result") == "Failed" and len(res["failures"]) < 10:
                    msg = case.find("./failure/message")
                    res["failures"].append(f"{case.get('fullname', '?')}: {(msg.text or '').strip()[:240] if msg is not None else ''}")
        res["ok"] = res["ran"] and res["failed"] == 0 and res["total"] > 0
        return res

    async def _package(self, gh, art: dict, d: Path) -> dict:
        """The Xbox package from the Windows job: the unsigned .appx/.msix and NovaBuild's nova-build.json."""
        zpath = await self._download(gh, art, d / "uwp.zip", MAX_ARTIFACT)
        out: dict = {"ok": False}
        with zipfile.ZipFile(zpath) as z:
            names = [m for m in z.infolist() if "/" not in m.filename.strip("/")]
            pkgs = [m for m in names if m.filename.lower().endswith((".appx", ".msix"))]
            info = next((m for m in names if m.filename == "nova-build.json"), None)
            if info and info.file_size < 1_000_000:
                try:
                    out["facts"] = json.loads(z.read(info))
                except ValueError:
                    out["facts"] = {}
            if not pkgs:
                out["error"] = "the Windows job uploaded no package"
                return out
            target = d / ("package" + Path(pkgs[0].filename).suffix.lower())
            h = hashlib.sha256()
            with z.open(pkgs[0]) as src, open(target, "wb") as dst:
                while True:
                    chunk = src.read(1 << 20)
                    if not chunk:
                        break
                    h.update(chunk)
                    dst.write(chunk)
            out.update(ok=True, path=str(target), name=pkgs[0].filename, bytes=target.stat().st_size, sha256=h.hexdigest(),
                       dependencies=sorted(m.filename for m in z.infolist() if m.filename.startswith("dependencies/"))[:10])
        zpath.unlink(missing_ok=True)
        return out

    async def _upload(self, tid: int, action: str, path: Path) -> dict:
        """Hand a CI build to the agent workspace (PUT, streamed): a browser build is played there by nova-webcheck."""
        size = path.stat().st_size

        async def chunks():
            with open(path, "rb") as f:
                while True:
                    b = f.read(1 << 20)
                    if not b:
                        break
                    yield b
        r = await self.agent._runner("PUT", f"/tasks/{tid}/{action}", content=chunks(),
                                     headers={"content-length": str(size)}, timeout=900)
        return r.json()

    # ── facts for the quality gate and for app/xbox.py ────────────────────────────────────────────────────────────
    async def facts(self, tid: int, xf: dict, mode: str) -> dict:
        """Runner facts + the CI run, and (verification of a Game Studio game) NOVA's own playtest in the owner's real
        Unity Editor, both at the same time."""
        if mode != "web":
            return await self._facts_ci(tid, xf, mode)
        pc = asyncio.create_task(self.pc_verify(tid, dict(xf or {})))
        try:
            out = await self._facts_ci(tid, xf, mode)
        finally:
            try:
                got = await pc
            except Exception as e:  # noqa: BLE001 — the PC part never breaks verification
                got = {"ran": False, "required": False, "reason": f"{e.__class__.__name__}: {str(e)[:200]}"}
        if got is not None:
            out["pc"] = got
        return out

    async def pc_verify(self, tid: int, xf: dict) -> Optional[dict]:
        """NOVA's playtest on the owner's PC (docs/GAME-STUDIO.md, "Agent playtests"): the task's commit compiled and
        tested in the real Editor; NovaMetrics checked against nova-game.json. Only for tasks of a Game Studio project
        whose owner allowed agent tests; None when it does not apply."""
        from .director import playtest_params
        from .gamestudio import StudioError
        from .gametargets import evaluate, load
        d = getattr(getattr(self.agent, "studio", None), "director", None)
        pid = d.project_of(tid) if d else None
        if not pid:
            return None
        g = load(xf.get("game_targets") or "")

        def no(reason: str) -> dict:
            return {"ran": False, "required": g["declared"], "reason": reason}
        chk = xf.get("unity_check") or {}
        if chk.get("ran") and not chk.get("ok"):
            return no("NOVA's static Unity check failed: fix those problems first")
        s = d.settings(pid)
        if not (s.get("agent") or s.get("auto")):
            return no("the owner has not allowed agent tests on their PC (Game Studio → Live Director settings)")
        try:
            d._need_relay(d.host._need_ready(), (1, 6, 0), "NOVA's playtest on the PC")
            end = time.time() + 600
            while d._playing(pid):                  # never interrupt the owner's game
                if time.time() > end:
                    return no("the owner was playing the game for 10 minutes; NOVA did not interrupt")
                await asyncio.sleep(self.POLL_S)
            job = await d.host.try_task(pid, tid, by="verify", playtest=playtest_params(g["playtest"]))
        except StudioError as e:
            return no(e.message)
        minutes = max(5, min(120, int(self.agent.ctrl.settings.get().get("agent_unity_pc_minutes", 30))))
        done = await d._wait_job(job["id"], minutes * 60, interval=min(2.0, self.POLL_S))
        if done.get("status") not in ("done", "failed"):
            return no(f"the PC did not answer within {minutes} minutes (Unity busy, PC asleep or relay stopped)")
        u = done.get("unity") or {}
        metrics = done.get("metrics")
        return {"ran": True, "required": g["declared"], "job": done["id"], "ok": done.get("ok") is True,
                "detail": done.get("detail", ""), "tests": u.get("tests") or {},
                "errors": [m for m in u.get("messages") or [] if m.get("severity") == "error"][:20],
                "metrics": metrics, "targets": evaluate(metrics, g["targets"]) if isinstance(metrics, dict) else [],
                "shots": done.get("shots") or [], "console": str(done.get("log") or "")[-2000:]}

    async def _facts_ci(self, tid: int, xf: dict, mode: str) -> dict:
        """Runner facts for a unity6 game (static check) + one CI run → the `xbox` facts NOVA judges and ingests."""
        st = self.agent.ctrl.settings.get()
        xf = dict(xf or {})
        chk = xf.get("unity_check") or {}
        if mode == "web" and not st.get("agent_unity_ci", True):
            xf["ci"] = {"ran": False, "reason": "Unity builds during verification are switched off (Settings → Xbox console)"}
            return xf
        if chk.get("ran") and not chk.get("ok"):
            xf["ci"] = {"ran": False, "reason": "NOVA's static Unity check failed: fix those problems first (no GitHub "
                        "Actions minutes were used)"}
            return xf
        minutes = max(10, min(180, int(st.get("agent_unity_ci_minutes", 60))))
        try:
            ci = await self.run(tid, mode, minutes * 60 * (2.5 if mode == "xbox" else 1))
        except Exception as e:  # noqa: BLE001 — GitHub or the workspace failed: recorded, never raised into the agent loop
            ci = {"ran": False, "reason": f"{e.__class__.__name__}: {getattr(e, 'message', str(e))[:300]}"}
        web_zip, uwp = ci.pop("web_zip", None), ci.pop("uwp", None)
        xf["ci"] = ci
        commit = ci.get("commit", "")
        if web_zip:
            try:
                web = await self._upload(tid, "xbox-web", Path(web_zip))
            except Exception as e:  # noqa: BLE001
                web = {"ok": False, "ran": True, "error": f"{e.__class__.__name__}: {getattr(e, 'message', str(e))[:200]}"}
            web.update(source={"commit": commit, "dirty": False}, engine_version=f"Unity {xf.get('unity_version', '')}".strip())
            xf["web"] = web
        facts = (uwp or {}).get("facts") or {}
        build = {"ok": None, "stage": "ci_web" if mode == "web" else "ci", "engine_id": "unity6",
                 "engine": {"id": "unity6", "editor": facts.get("unity", "")}, "name": facts.get("name") or xf.get("name", ""),
                 "identity": facts.get("identity") or xf.get("identity", ""), "version": facts.get("version", ""),
                 "detail": "browser build only (press Build for Xbox for the package)" if mode == "web" else ""}
        if mode == "xbox":
            if uwp and uwp.get("ok"):
                try:
                    await self._upload(tid, "xbox-package", Path(uwp["path"]))
                    build.update(ok=True, stage="package", package_sha256=uwp["sha256"], package_bytes=uwp["bytes"],
                                 compiler=f"Unity {facts.get('unity', '?')} IL2CPP + msbuild (GitHub Actions, windows)",
                                 dependencies=uwp.get("dependencies", []))
                    xf["package"] = uwp["name"]
                except Exception as e:  # noqa: BLE001
                    build.update(ok=False, error=f"could not hand the package to the workspace: {getattr(e, 'message', e)}"[:300])
            else:
                build.update(ok=False, error=(uwp or {}).get("error") or ci.get("reason") or "the Windows job produced no package",
                             log="\n".join(ci.get("errors") or [])[-3000:])
        xf["build"] = build
        xf["tests"] = ci.get("tests") or {"ran": False, "detail": ci.get("reason") or "the Unity tests did not run"}
        return xf
