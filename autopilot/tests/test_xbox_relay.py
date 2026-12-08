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
from xbox_portal_mock import Portal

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
    assert sorted(names) == ["nova-xbox-relay/README.txt", "nova-xbox-relay/nova_unity_host.py",
                             "nova-xbox-relay/nova_xbox_relay.py", "nova-xbox-relay/xbox-relay.ps1"]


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
    monkeypatch.setattr(relay.time, "sleep", lambda s: None)
    calls = {"n": 0}
    real_stat = relay.CONFIG.stat

    class Stop(Exception):
        pass

    def fake_cycle(nova, cfg):
        seen.append(cfg["console"]["pin_sha256"])
        calls["n"] += 1
        if calls["n"] == 1:   # `repin` writes the file while the relay runs
            c = relay.load_config()
            c["console"]["pin_sha256"] = "1" * 64
            relay.save_config(c)
            import os
            os.utime(relay.CONFIG, (real_stat().st_atime, real_stat().st_mtime + 5))
            return 5, []
        raise Stop
    monkeypatch.setattr(relay, "cycle", fake_cycle)
    with pytest.raises(Stop):
        relay.cmd_run(SimpleNamespace(once=False))
    assert seen == ["0" * 64, "1" * 64]


async def test_owner_trusts_the_consoles_new_certificate_from_nova(agents, relay, portal):
    """After a restart into Developer Mode the console shows a new Device Portal certificate. The owner approves the
    exact fingerprint in NOVA (no visit to the relay PC); the relay pins it only if the console still shows it and the
    same console answers behind it."""
    ctrl, router, mgr, runner, gh, admin = agents(quality=True, workflow=True)
    await admin.post("/autopilot/api/xbox/console", headers=WRITE, json={"host": "192.168.1.134", "pin_sha256": "0" * 64})
    code = (await admin.post("/autopilot/api/xbox/pairing", headers=WRITE)).json()["code"]
    token = (await admin.post("/autopilot/api/xbox/relay/pair", json={"code": code})).json()["token"]
    cfg = config(relay, portal, token, pin="0" * 64)          # the certificate the relay pinned is no longer the console's
    real = relay.device_fingerprint("127.0.0.1", portal.port)
    nova = relay.Nova("https://ai.example", token, opener=AsgiOpener(admin, asyncio.get_running_loop()))

    async def cycle():
        return (await asyncio.to_thread(relay.cycle, nova, cfg))[1]

    await cycle()
    st = (await admin.get("/autopilot/api/xbox", headers=ADMIN)).json()
    assert st["state"] == "certificate_changed"
    assert st["certificate_trust"] == {"fingerprint": real, "possible": True, "reason": ""}
    stale = await admin.post("/autopilot/api/xbox/console/trust-certificate", headers=WRITE, json={"fingerprint": "1" * 64})
    assert stale.status_code == 409 and stale.json()["error"] == "stale"
    ok = await admin.post("/autopilot/api/xbox/console/trust-certificate", headers=WRITE, json={"fingerprint": real})
    assert ok.status_code == 200 and ok.json()["action"] == "trust_certificate"
    again = await admin.post("/autopilot/api/xbox/console/trust-certificate", headers=WRITE, json={"fingerprint": real})
    assert again.status_code == 409 and again.json()["error"] == "busy"

    res = await cycle()
    assert res[0]["ok"] and real[:12] in res[0]["detail"], res
    assert relay.load_config()["console"]["pin_sha256"] == real
    await cycle()
    st = (await admin.get("/autopilot/api/xbox", headers=ADMIN)).json()
    assert st["state"] == "online" and st["certificate_trust"] is None
    assert st["console"]["pin_sha256"] == real                # NOVA's copy follows
    gone = await admin.post("/autopilot/api/xbox/console/trust-certificate", headers=WRITE, json={"fingerprint": real})
    assert gone.status_code == 409 and gone.json()["error"] == "not_needed"


def test_relay_refuses_a_certificate_the_owner_did_not_approve_or_another_device(relay, portal):
    real = relay.device_fingerprint("127.0.0.1", portal.port)
    cfg = config(relay, portal, "t", pin="0" * 64)
    res = relay.trust_certificate(cfg, "1" * 64)
    assert not res["ok"] and "nothing changed" in res["detail"] and relay.load_config()["console"]["pin_sha256"] == "0" * 64
    res = relay.trust_certificate(cfg, "not-a-fingerprint")
    assert not res["ok"] and relay.load_config()["console"]["pin_sha256"] == "0" * 64
    portal.machine = "SOMEONE-ELSES-PC"
    res = relay.trust_certificate(cfg, real)
    assert not res["ok"] and "different device" in res["detail"]
    assert relay.load_config()["console"]["pin_sha256"] == "0" * 64 and cfg["console"]["pin_sha256"] == "0" * 64
    portal.machine = "XBOX"
    assert relay.trust_certificate(cfg, real)["ok"] and relay.load_config()["console"]["pin_sha256"] == real
    assert relay.trust_certificate(cfg, real)["detail"] == "the console's certificate is already trusted"


async def test_capability_probe_is_read_only_and_reports_what_the_console_answers(agents, relay, portal, tmp_path):
    ctrl, router, mgr, runner, gh, admin = agents(quality=True, workflow=True)
    await admin.post("/autopilot/api/xbox/console", headers=WRITE, json={"host": "192.168.1.134"})
    code = (await admin.post("/autopilot/api/xbox/pairing", headers=WRITE)).json()["code"]
    token = (await admin.post("/autopilot/api/xbox/relay/pair", json={"code": code})).json()["token"]
    cfg = config(relay, portal, token)
    nova = relay.Nova("https://ai.example", token, opener=AsgiOpener(admin, asyncio.get_running_loop()))
    await asyncio.to_thread(relay.cycle, nova, cfg)
    portal.requests.clear()
    j = (await admin.post("/autopilot/api/xbox/probe", headers=WRITE)).json()
    assert j["action"] == "probe" and j["status"] == "queued"
    _, res = await asyncio.to_thread(relay.cycle, nova, cfg)
    assert res[0]["ok"] and "endpoints answered" in res[0]["detail"]
    assert {m for m, _ in portal.requests} == {"GET"}                      # nothing started, injected or changed
    job = (await admin.get("/autopilot/api/xbox", headers=ADMIN)).json()
    rows = ctrl.db.all("SELECT result FROM xbox_jobs WHERE action='probe'")
    pr = json.loads(rows[0]["result"])["probe"]
    eps = {e["path"]: e for e in pr["endpoints"]}
    assert eps["/ext/xbox/info"]["ok"] and eps["/ext/xbox/info"]["facts"]["ConsoleType"] == "Xbox Series X"
    assert "Secret" not in eps["/ext/xbox/info"]["facts"]                   # only whitelisted facts are kept
    assert eps["/ext/remoteinput/controllers"]["ok"] is False and eps["/ext/remoteinput/controllers"]["status"] == 404
    assert pr["screenshot_fps"] > 0 and len(pr["screenshots"]) == 5
    assert job["state"] == "online"


async def test_pairing_without_a_console_keeps_the_code_and_serves_unity(agents, relay, monkeypatch):
    """2026-12-08, owner's laptop: `pair` used the one-time code, then timed out on the switched-off Xbox and saved
    nothing, so `unity-setup` refused (`not paired yet`). Pairing is saved before the console is contacted; without a
    console the relay still polls NOVA and runs Unity jobs."""
    ctrl, router, mgr, runner, gh, admin = agents()
    loop = asyncio.get_running_loop()
    opener = AsgiOpener(admin, loop)
    real_nova = relay.Nova
    monkeypatch.setattr(relay, "Nova", lambda url, token="", opener_=None: real_nova(url, token, opener=opener))

    async def pair(**kw):
        code = (await admin.post("/autopilot/api/xbox/pairing", headers=WRITE)).json()["code"]
        a = SimpleNamespace(nova="https://ai.example", code=code, host=None, port=None, user=None, **kw)
        return await asyncio.to_thread(relay.cmd_pair, a)

    assert await pair(unity_only=True) == 0
    cfg = relay.load_config()
    assert cfg["console"] is None and cfg["relay_id"]
    # an address that does not answer (console off): still paired, without a console
    monkeypatch.setattr(relay, "device_fingerprint", lambda h, p, timeout=5: (_ for _ in ()).throw(TimeoutError()))
    kw = {"unity_only": False}
    code = (await admin.post("/autopilot/api/xbox/pairing", headers=WRITE)).json()["code"]
    a = SimpleNamespace(nova="https://ai.example", code=code, host="192.168.1.143", port=None, user=None, **kw)
    assert await asyncio.to_thread(relay.cmd_pair, a) == 0
    cfg = relay.load_config()
    assert cfg["console"] is None

    class Host:
        cfg = {}

        def status(self):
            return {"enabled": True, "root": "NovaUnity", "uloop": "1.0.0", "projects": {}}

        def run(self, action, params):
            return {"ok": True, "detail": f"{action} ran"}

    nova = real_nova(cfg["nova"], relay.unseal(cfg["token"]), opener=opener)
    _, res = await asyncio.to_thread(relay.cycle, nova, cfg, relay.Console, lambda c: Host())
    assert res == []
    sent = json.loads(opener.sent[-1][3])
    assert sent["console"]["reachable"] is False and "Unity" in sent["console"]["detail"]
    assert sent["unity"]["enabled"] is True
    assert relay.trust_certificate(cfg, "ab" * 32)["ok"] is False
