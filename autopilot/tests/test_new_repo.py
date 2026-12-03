"""“New repository” in New request: the controller creates it on GitHub with the saved token (owner request 2026-12-03)."""
import pytest

from test_agent import ADMIN, WRITE, agents  # noqa: F401  (agents is a fixture)

pytestmark = pytest.mark.asyncio


async def test_new_repository_is_created_private_with_a_first_commit(agents):
    ctrl, router, mgr, runner, gh, admin = agents()
    mgr.set_github_token("github_pat_" + "a" * 30)
    r = await admin.post("/autopilot/api/agent/repos", headers=WRITE, json={"name": "my-new-site"})
    assert r.status_code == 200, r.text
    assert r.json()["repo"] == {"name": "octo/my-new-site", "default_branch": "main", "private": True,
                                "url": "https://github.com/octo/my-new-site"}
    method, path, body = [c for c in gh.calls if c[1] == "/user/repos"][-1]
    assert method == "POST" and body["private"] is True and body["auto_init"] is True and body["name"] == "my-new-site"
    assert any("repository created: octo/my-new-site" in e["message"] for e in ctrl.db.events(20))
    r = await admin.post("/autopilot/api/agent/repos", headers=WRITE, json={"name": "public-one", "private": False})
    assert r.json()["repo"]["private"] is False


async def test_new_repository_errors_are_explained(agents):
    ctrl, router, mgr, runner, gh, admin = agents()
    r = await admin.post("/autopilot/api/agent/repos", headers=WRITE, json={"name": "site"})
    assert r.status_code == 400 and "GitHub token" in r.json()["message"]            # no token: nothing is sent
    assert not [c for c in gh.calls if c[1] == "/user/repos"]
    mgr.set_github_token("github_pat_" + "a" * 30)
    for bad in ("my site", "../x", "..", "a/b", "x.git"):
        r = await admin.post("/autopilot/api/agent/repos", headers=WRITE, json={"name": bad})
        assert r.status_code in (400, 422), bad
    gh.create_status, gh.create_message = 422, "Repository creation failed."
    r = await admin.post("/autopilot/api/agent/repos", headers=WRITE, json={"name": "taken"})
    assert r.status_code == 409 and r.json()["error"] == "repo_exists"
    gh.create_status, gh.create_message = 403, "Resource not accessible by personal access token"
    r = await admin.post("/autopilot/api/agent/repos", headers=WRITE, json={"name": "site"})
    assert r.status_code == 403 and r.json()["error"] == "repo_forbidden" and "Administration" in r.json()["message"]


async def test_creating_a_repository_needs_the_write_guard(agents):
    ctrl, router, mgr, runner, gh, admin = agents()
    mgr.set_github_token("github_pat_" + "a" * 30)
    r = await admin.post("/autopilot/api/agent/repos", headers=ADMIN, json={"name": "site"})
    assert r.status_code in (401, 403)
    assert not [c for c in gh.calls if c[1] == "/user/repos"]
