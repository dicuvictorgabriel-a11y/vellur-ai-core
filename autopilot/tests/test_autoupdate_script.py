"""bin/vac-autoupdate run, executed for real against a local fake of GitHub and of the dashboard API (no network).

Owner 2026-12-05: new NOVA versions should install without the owner approving each one. The switch is the owner's
(POST /autopilot/api/release/auto); the installer then installs the newest commit of the branch, with every other rule
unchanged: tests must have passed, nothing installs while an agent task runs, and a commit that failed is not retried.
"""
import io
import json
import os
import shutil
import subprocess
import tarfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "bin" / "vac-autoupdate"
NEW, OLD = "c" * 40, "d" * 40


def tarball(install_ok: bool, agent_status: str) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        body = (f"#!/bin/bash\necho installed > \"$VAC_HOME/marker\"\necho '{agent_status}' > \"$VAC_HOME/.agent-update\"\n".encode()
                if install_ok else b"#!/bin/bash\nexit 1\n")
        info = tarfile.TarInfo("repo-x/install.sh")
        info.size, info.mode = len(body), 0o755
        t.addfile(info, io.BytesIO(body))
    return buf.getvalue()


class Fake:
    def __init__(self):
        self.pending = {"approved": "", "approved_at": 0, "request": "", "auto": False}
        self.ci = "success"
        self.check_name = "tests"
        self.tasks = []
        self.install_ok = True
        self.agent_status = "agent workspace rebuilt"
        self.reports = []
        self.downloads = 0


@pytest.fixture()
def fake(tmp_path):
    f = Fake()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, code, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else (body if isinstance(body, str) else json.dumps(body)).encode()
            self.send_response(code)
            self.send_header("content-type", ctype)
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            p = self.path
            if p.startswith("/local/autopilot/api/release/pending"):
                return self.send(200, f.pending)
            if p.startswith("/local/autopilot/api/agent"):
                return self.send(200, {"tasks": f.tasks})
            if p.startswith("/api/repos/o/r/commits/") and p.endswith("check-runs?per_page=100"):
                return self.send(200, {"check_runs": [{"name": f.check_name, "status": "completed", "conclusion": f.ci}]})
            if p.startswith("/api/repos/o/r/commits/"):
                return self.send(200, NEW, "text/plain")
            if p.startswith("/codeload/o/r/tar.gz/"):
                f.downloads += 1
                return self.send(200, tarball(f.install_ok, f.agent_status), "application/gzip")
            return self.send(404, {})

        def do_POST(self):
            n = int(self.headers.get("content-length") or 0)
            body = self.rfile.read(n)
            if self.path.startswith("/local/autopilot/api/release/report"):
                f.reports.append(json.loads(body or b"{}"))
                return self.send(200, {})
            return self.send(404, {})

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    dest = tmp_path / "opt"
    dest.mkdir()
    (dest / ".env").write_text("AUTOPILOT_ADMIN_SECRET=x\n")
    (dest / ".release-sha").write_text(OLD + "\n")
    f.env = dict(os.environ, VAC_HOME=str(dest), AUTOUPDATE_REPO="o/r", AUTOUPDATE_API=base + "/api",
                 AUTOUPDATE_CODELOAD=base + "/codeload", AUTOUPDATE_GITHUB=base + "/gh", AUTOUPDATE_LOCAL_API=base + "/local",
                 AUTOUPDATE_LOG=str(tmp_path / "log"), AUTOUPDATE_VAC="/bin/true", AUTOUPDATE_UNIT_DIR=str(tmp_path))
    f.dest = dest
    yield f
    srv.shutdown()


def run(f):
    subprocess.run(["bash", str(SCRIPT), "run"], env=f.env, capture_output=True, text=True, timeout=60)
    return (f.dest / ".release-sha").read_text().strip()


pytestmark = pytest.mark.skipif(not shutil.which("curl") or not shutil.which("flock"), reason="needs curl and flock")


def test_nothing_installs_without_approval_or_the_owners_switch(fake):
    assert run(fake) == OLD and fake.downloads == 0


def test_switch_on_installs_the_newest_commit_after_its_tests(fake):
    fake.pending["auto"] = True
    fake.ci = "failure"
    assert run(fake) == OLD and fake.downloads == 0               # tests failed: never installed
    fake.ci, fake.tasks = "success", [{"id": 7, "state": "running"}]
    assert run(fake) == OLD and fake.downloads == 0               # an agent task runs: waits
    fake.tasks = [{"id": 7, "state": "done"}]
    assert run(fake) == NEW and (fake.dest / "marker").is_file()
    assert any(r["last"].startswith("installed ccccccc") and r["last"].endswith("; agent workspace rebuilt") for r in fake.reports)
    assert run(fake) == NEW and fake.downloads == 1               # already installed: nothing more


def test_a_failed_commit_is_not_retried_automatically(fake):
    fake.pending["auto"] = True
    fake.install_ok = False
    assert run(fake) == OLD and fake.downloads == 1
    assert run(fake) == OLD and fake.downloads == 1               # the same commit is not downloaded again
    assert (fake.dest / ".release-failed").read_text().strip() == NEW


def test_automatic_install_requires_a_successful_tests_workflow(fake):
    fake.pending["auto"] = True
    fake.check_name = "lint"
    assert run(fake) == OLD and fake.downloads == 0
    fake.check_name, fake.ci = "tests", "skipped"
    assert run(fake) == OLD and fake.downloads == 0


def test_runner_rebuild_failure_restores_the_installed_baseline(fake):
    fake.pending["auto"] = True
    fake.agent_status = "agent workspace NOT updated"
    previous = fake.dest / "releases" / OLD
    previous.mkdir(parents=True)
    (previous / "install.sh").write_text(
        'echo restored > "$VAC_HOME/marker"\necho "agent workspace rebuilt" > "$VAC_HOME/.agent-update"\n'
    )
    (fake.dest / ".release-current").write_text(str(previous) + "\n")
    with (fake.dest / ".env").open("a") as env:
        env.write("COMPOSE_PROFILES=autopilot,agent\n")
    assert run(fake) == OLD
    assert (fake.dest / "marker").read_text().strip() == "restored"
    assert (fake.dest / ".release-current").read_text().strip() == str(previous)
    assert "previous version was restored" in fake.reports[-1]["last"]
