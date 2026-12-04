"""The home relay (xbox/relay/nova_xbox_relay.py) against NOVA's real Xbox service and a local mock Device Portal.

Proves: certificate pinning before credentials, diagnostics (unreachable / awaiting auth / wrong device), deploy with
the certificate trusted once, SHA-256 checks of what NOVA serves, launch evidence (process + screenshot), credentials
never sent to NOVA or logged, no uninstall ever, and jobs reported once. It does not prove anything about a real Xbox."""
import asyncio
import importlib.util
import json
import urllib.error
import urllib.request
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_agent import ADMIN, WRITE, agents, wait_final  # noqa: F401
from test_xbox import run_xbox_task
from xbox_portal_mock import Portal, renew

RELAY = Path(__file__).resolve().parents[1] / "app" / "static" / "xbox-relay" / "nova_xbox_relay.py"


@pytest.fixture
def relay(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_RELAY_HOME", str(tmp_path / "relay-home"))
    monkeypatch.setenv("NOVA_RELAY_LAUNCH_WAIT", "0")
    spec = importlib.util.spec_from_file_location("nova_xbox_relay", RELAY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def portal(tmp_path):
    p = Portal(tmp_path)
    yield p
    p.close()


class AsgiOpener:
    """urllib-style opener that sends the relay's requests to NOVA's ASGI app (in the test's event loop)."""

    def __init__(self, admin, loop):
        self.admin, self.loop, self.sent = admin, loop, []

    def __call__(self, req, timeout=60):
        path = req.full_url.split("://", 1)[1].split("/", 1)[1]
        headers = {k: v for k, v in req.header_items()}
        self.sent.append((req.get_method(), "/" + path, headers, req.data or b""))
        fut = asyncio.run_coroutine_threadsafe(
            self.admin.request(req.get_method(), "/" + path, content=req.data, headers=headers), self.loop)
        r = fut.result(30)
        if r.status_code >= 400:
            raise urllib.error.HTTPError(req.full_url, r.status_code, r.text, {}, BytesIO(r.content))
        return _Resp(r.content)


class _Resp:
    def __init__(self, data):
        self.data = data

    def read(self):
        return self.data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def config(relay, portal, token, pin=None, password=None):
    fp = relay.device_fingerprint("127.0.0.1", portal.port)
    cfg = {"nova": "https://ai.example", "token": relay.seal(token),
           "console": {"host": "127.0.0.1", "port": portal.port, "pin_sha256": pin or fp, "user": portal.user,
                       "password": relay.seal(password or portal.password), "identity": {"machine_name": "XBOX"}}}
    relay.save_config(cfg)
    return cfg


def test_diagnosis_pins_the_certificate_and_reports_states(relay, portal, tmp_path):
    cfg = config(relay, portal, "t")
    d = relay.Console(cfg).diagnose()
    assert d["reachable"] and d["auth"] == "ok" and d["pin_ok"] and d["identity_ok"] and d["os_version"] == "10.0.26100.9662"
    # wrong pin: nothing (no credentials) is sent to the device
    before = len(portal.requests)
    d = relay.Console(config(relay, portal, "t", pin="0" * 64)).diagnose()
    assert d["pin_ok"] is False and "certificate changed" in d["detail"] and len(portal.requests) == before
    d = relay.Console(config(relay, portal, "t", password="wrong")).diagnose()
    assert d["auth"] == "required"
    portal.machine = "SOMEONE-ELSES-PC"
    d = relay.Console(config(relay, portal, "t")).diagnose()
    assert d["identity_ok"] is False and "different device" in d["detail"]
    off = dict(cfg, console=dict(cfg["console"], port=1))
    d = relay.Console(off).diagnose()
    assert d["reachable"] is False and "Retail Mode" in d["detail"]
    # the config on disk never holds the password in clear on Windows; elsewhere the file is private
    import os
    if os.name != "nt":
        assert (relay.CONFIG.stat().st_mode & 0o077) == 0


async def test_relay_deploys_and_launches_through_nova(agents, relay, portal, tmp_path):
    ctrl, router, mgr, runner, gh, admin = agents(quality=True, workflow=True)
    tid = await run_xbox_task(mgr, runner, tmp_path)
    bid = (await admin.get(f"/autopilot/api/xbox/tasks/{tid}", headers=ADMIN)).json()["builds"][0]["id"]
    await admin.post("/autopilot/api/xbox/console", headers=WRITE, json={"host": "192.168.1.134"})
    code = (await admin.post("/autopilot/api/xbox/pairing", headers=WRITE)).json()["code"]
    token = (await admin.post("/autopilot/api/xbox/relay/pair", json={"code": code})).json()["token"]
    cfg = config(relay, portal, token)
    opener = AsgiOpener(admin, asyncio.get_running_loop())
    nova = relay.Nova("https://ai.example", token, opener=opener)

    async def cycle():
        return await asyncio.to_thread(relay.cycle, nova, cfg)

    _, res = await cycle()
    assert res == []
    assert (await admin.get("/autopilot/api/xbox", headers=ADMIN)).json()["state"] == "online"
    await admin.post(f"/autopilot/api/xbox/builds/{bid}/actions", headers=WRITE, json={"action": "deploy"})
    _, res = await cycle()
    assert res[0]["ok"], res
    assert len(portal.certs) == 1 and res[0]["package_full_name"] == "Nova.G_1.0.0.1_x64__abc123xyz"
    b = (await admin.get(f"/autopilot/api/xbox/builds/{bid}", headers=ADMIN)).json()
    assert {s["key"]: s["status"] for s in b["stages"]}["deployed"] == "done"
    # updating (same build again) trusts the certificate only once and never uninstalls anything
    await admin.post(f"/autopilot/api/xbox/builds/{bid}/actions", headers=WRITE, json={"action": "deploy"})
    await cycle()
    assert len(portal.certs) == 1
    assert not any(m == "DELETE" and p == "/api/app/packagemanager/package" for m, p in portal.requests)
    assert any(p["PackageFullName"].startswith("Microsoft.SomeoneElsesGame") for p in portal.packages)

    await admin.post(f"/autopilot/api/xbox/builds/{bid}/actions", headers=WRITE, json={"action": "launch"})
    _, res = await cycle()
    assert res[0]["running"] is True
    b = (await admin.get(f"/autopilot/api/xbox/builds/{bid}", headers=ADMIN)).json()
    st = {s["key"]: s["status"] for s in b["stages"]}
    assert st["launched"] == "done" and st["hardware_verified"] == "unknown"
    assert b["jobs"][0]["screenshot"]

    # the Device Portal password never travels to NOVA (only this PC knows it)
    for _, _, headers, body in opener.sent:
        assert portal.password not in body.decode("latin-1") and portal.password not in json.dumps(headers)

    # a refused install is reported once, with the console's reason, and the build stays
    portal.refuse_install = True
    await admin.post(f"/autopilot/api/xbox/builds/{bid}/actions", headers=WRITE, json={"action": "deploy"})
    _, res = await cycle()
    assert not res[0]["ok"] and "0x80073CFF" in res[0]["detail"]
    _, res = await cycle()
    assert res == []          # not retried


async def test_relay_refuses_a_package_that_does_not_match_nova(agents, relay, portal, tmp_path):
    ctrl, router, mgr, runner, gh, admin = agents(quality=True, workflow=True)
    tid = await run_xbox_task(mgr, runner, tmp_path)
    bid = (await admin.get(f"/autopilot/api/xbox/tasks/{tid}", headers=ADMIN)).json()["builds"][0]["id"]
    await admin.post("/autopilot/api/xbox/console", headers=WRITE, json={"host": "192.168.1.134"})
    code = (await admin.post("/autopilot/api/xbox/pairing", headers=WRITE)).json()["code"]
    token = (await admin.post("/autopilot/api/xbox/relay/pair", json={"code": code})).json()["token"]
    cfg = config(relay, portal, token)
    ctrl.db.x("UPDATE xbox_builds SET sha256=? WHERE id=?", ("f" * 64, bid))
    await admin.post(f"/autopilot/api/xbox/builds/{bid}/actions", headers=WRITE, json={"action": "deploy"})
    nova = relay.Nova("https://ai.example", token, opener=AsgiOpener(admin, asyncio.get_running_loop()))
    _, res = await asyncio.to_thread(relay.cycle, nova, cfg)
    assert not res[0]["ok"] and "SHA-256" in res[0]["detail"]
    assert not any(p == "/api/app/packagemanager/package" for _, p in portal.requests)


def test_relay_has_no_uninstall_or_mode_switch_code():
    src = RELAY.read_text()
    assert ".uninstall(" not in src and "DELETE" not in src.replace('"DELETE"', "")
    assert "devmode" not in src.lower() and "retail" not in src.lower().replace("retail mode", "")


async def test_relay_kit_download_is_owner_only_and_has_no_secrets(agents):
    ctrl, router, mgr, runner, gh, admin = agents()
    assert (await admin.get("/autopilot/api/xbox/relay-kit.zip")).status_code == 401
    r = await admin.get("/autopilot/api/xbox/relay-kit.zip", headers=ADMIN)
    import io
    import zipfile
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert sorted(names) == ["nova-xbox-relay/README.txt", "nova-xbox-relay/nova_xbox_relay.py",
                             "nova-xbox-relay/xbox-relay.ps1"]


def test_pairing_explains_a_code_typed_as_the_address(relay):
    """The owner typed the pairing code at the address prompt: the relay says so instead of a bare refusal."""
    assert relay.nova_address("7DBD-8680-78FA")[1].startswith("That is the pairing code")
    assert relay.nova_address("ai.example.com") == ("https://ai.example.com", "")
    assert relay.nova_address("https://ai.example.com/") == ("https://ai.example.com", "")
    assert relay.nova_address("http://ai.example.com")[0] == ""


def test_repin_trusts_the_current_certificate_only_when_confirmed(relay, portal, monkeypatch):
    config(relay, portal, "t", pin="0" * 64)
    monkeypatch.setattr("builtins.input", lambda *_: "n")
    assert relay.cmd_repin(SimpleNamespace(yes=False)) == 1
    assert relay.load_config()["console"]["pin_sha256"] == "0" * 64
    monkeypatch.setattr("builtins.input", lambda *_: "y")
    assert relay.cmd_repin(SimpleNamespace(yes=False)) == 0
    cfg = relay.load_config()
    assert cfg["console"]["pin_sha256"] == relay.device_fingerprint("127.0.0.1", portal.port)
    assert cfg["console"]["identity"] == {"machine_name": "XBOX"}
    assert relay.Console(cfg).diagnose()["pin_ok"] is True


def test_only_one_relay_runs_and_it_reloads_changed_settings(relay, portal, monkeypatch):
    first = relay.single_instance()
    assert first is not None
    assert relay.cmd_run(SimpleNamespace(once=True)) == 0          # a second copy stops at once
    first.close()
    config(relay, portal, "t", pin="0" * 64)
    seen = []

    class Stop(BaseException):     # the relay keeps going on ordinary errors; only this ends the test loop
        pass

    def fake_cycle(nova, cfg):
        seen.append(cfg["console"]["pin_sha256"])
        if len(seen) == 2:
            raise Stop
        return 5, []

    def repin_while_waiting(_seconds):   # `repin` in another window while the relay waits between polls
        c = relay.load_config()
        c["console"]["pin_sha256"] = "1" * 64
        relay.save_config(c)
        st = relay.CONFIG.stat()
        import os
        os.utime(relay.CONFIG, (st.st_atime, st.st_mtime + 5))
    monkeypatch.setattr(relay, "cycle", fake_cycle)
    monkeypatch.setattr(relay.time, "sleep", repin_while_waiting)
    with pytest.raises(Stop):
        relay.cmd_run(SimpleNamespace(once=False))
    assert seen == ["0" * 64, "1" * 64]



def open_config(relay, portal, pin=None):
    """The owner's setup: Remote Access without authentication, no password stored, identity recorded."""
    portal.password = None
    cfg = {"nova": "https://ai.example", "token": relay.seal("t"),
           "console": {"host": "127.0.0.1", "port": portal.port, "user": "", "password": relay.seal(""),
                       "pin_sha256": pin or relay.device_fingerprint("127.0.0.1", portal.port),
                       "identity": {"machine_name": "XBOX"}}}
    relay.save_config(cfg)
    return cfg


def test_console_restart_new_certificate_is_accepted_only_from_the_same_console(relay, portal):
    cfg = open_config(relay, portal)
    old = cfg["console"]["pin_sha256"]
    renew(portal)                                            # restart / mode switch: new certificate
    c = relay.Console(cfg)
    d = c.diagnose()
    new = relay.device_fingerprint("127.0.0.1", portal.port)
    assert new != old and d["pin_ok"] is True and d["auth"] == "ok" and d["identity_ok"] is True
    assert c.renewed == {"pin_sha256": new} and "new console certificate" in d["renewed"]
    # an impostor: its certificate names another machine -> nothing is sent to it, not even a request
    renew(portal, machine="SOMEONE-ELSE")
    before = len(portal.requests)
    d = relay.Console(dict(cfg, console=dict(cfg["console"], pin_sha256=new))).diagnose()
    assert d["pin_ok"] is False and "could not prove" in d["detail"] and len(portal.requests) == before
    # a device whose certificate claims "XBOX" but whose Device Portal reports another name -> refused
    renew(portal)
    portal.machine = "SOMEONE-ELSE"
    d = relay.Console(dict(cfg, console=dict(cfg["console"], pin_sha256=new))).diagnose()
    assert d["pin_ok"] is False


def test_with_a_password_stored_a_new_certificate_still_needs_repin(relay, portal):
    cfg = config(relay, portal, "t")                         # Device Portal login stored on the PC
    renew(portal)
    before = len(portal.requests)
    d = relay.Console(cfg).diagnose()
    assert d["pin_ok"] is False and "repin" in d["detail"] and len(portal.requests) == before   # password never sent


def test_cycle_saves_the_renewed_certificate_and_a_new_address(relay, portal, monkeypatch):
    cfg = open_config(relay, portal)
    renew(portal)

    class FakeNova:
        def request(self, method, path, body=None, raw=False, timeout=60):
            self.last = body
            return {"jobs": [], "poll_interval": 10}
    nova = FakeNova()
    relay.cycle(nova, cfg)
    assert relay.load_config()["console"]["pin_sha256"] == relay.device_fingerprint("127.0.0.1", portal.port)
    assert nova.last["console"]["pin_ok"] is True
    # the router gave the console another address: the relay finds it on the home subnet by itself
    cfg = relay.load_config()
    cfg["console"]["host"] = "127.0.0.2"                   # nothing listens there any more
    relay.save_config(cfg)
    monkeypatch.setattr(relay, "neighbours", lambda host: ["127.0.0.3", "127.0.0.1"])
    relay._last_scan["at"] = 0
    relay.cycle(nova, cfg)
    saved = relay.load_config()["console"]
    assert saved["host"] == "127.0.0.1" and nova.last["console"]["address"] == f"127.0.0.1:{portal.port}"
    assert nova.last["console"]["reachable"] and "moved" in nova.last["console"]["renewed"]
    # searching is rate-limited while the console stays away (Retail Mode all day)
    cfg["console"]["host"] = "127.0.0.2"
    relay.save_config(cfg)
    assert relay.Console(relay.load_config()).diagnose()["reachable"] is False


def test_relay_updates_itself_from_its_nova_only_when_checked(tmp_path, monkeypatch):
    import hashlib
    monkeypatch.setenv("NOVA_RELAY_HOME", str(tmp_path / "home"))
    me = tmp_path / "nova_xbox_relay.py"
    me.write_bytes(RELAY.read_bytes())
    spec = importlib.util.spec_from_file_location("relay_copy", me)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    newer = RELAY.read_bytes().replace(f'VERSION = "{mod.VERSION}"'.encode(), b'VERSION = "9.9.9"')

    class FakeNova:
        def __init__(self, body):
            self.body, self.asked = body, 0

        def request(self, method, path, body=None, raw=False, timeout=60):
            assert path == "/autopilot/api/xbox/relay/script" and raw
            self.asked += 1
            return self.body
    same = FakeNova(newer)
    mod.self_update(same, {"version": mod.VERSION, "sha256": "x"})                    # not newer: not even asked
    assert same.asked == 0
    bad = FakeNova(newer + b"# tampered")
    mod.self_update(bad, {"version": "9.9.9", "sha256": hashlib.sha256(newer).hexdigest()})
    assert me.read_bytes() == RELAY.read_bytes()                                        # mismatch: kept
    broken = b'VERSION = "9.9.9"\ndef (:\n'
    mod.self_update(FakeNova(broken), {"version": "9.9.9", "sha256": hashlib.sha256(broken).hexdigest()})
    assert me.read_bytes() == RELAY.read_bytes()                                        # does not compile: kept
    with pytest.raises(mod.Restart):
        mod.self_update(FakeNova(newer), {"version": "9.9.9", "sha256": hashlib.sha256(newer).hexdigest()})
    assert me.read_bytes() == newer and me.with_suffix(".bak").read_bytes() == RELAY.read_bytes()
