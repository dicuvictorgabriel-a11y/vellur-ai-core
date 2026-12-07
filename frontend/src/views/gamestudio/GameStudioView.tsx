import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { EmptyState, LoadError, Loading, PageHeader } from "../../components/Ui";
import { ApiError } from "../../api/client";
import { useAsync } from "../../hooks";
import { navigate, type Route } from "../../router";
import { errorMessage, shortSha, timeAgo } from "../../utils";
import { useGameBridge } from "../live/bridge";
import {
  studioApi,
  type Hello,
  type Inspected,
  type LibraryItem,
  type LiveCommand,
  type OpResult,
  type PropDef,
  type SceneNode,
  type StudioOp,
  type StudioProject,
  type Transform,
  type Value,
  type Vec3,
} from "./api";
import { Director } from "./Director";
import { NativeHost } from "./NativeHost";
import "./gamestudio.css";

/** NOVA Game Studio (docs/GAME-STUDIO.md): edit a Unity game's scene in its real WebGL build, without AI and without a
 *  build per edit. Every edit is applied live in the running game first, then recorded by the controller as an
 *  operation (undo/redo, protection, saved to GitHub as Assets/Resources/nova-studio.json, applied by every build). */

export function GameStudioView({ route }: { route: Route }) {
  const id = Number(route.param) || 0;
  return id ? <Workspace id={id} /> : <Projects />;
}

/* ---------- project list, link and import ---------- */

function Projects() {
  const list = useAsync(() => studioApi.projects(), []);
  const [mode, setMode] = useState<"" | "link" | "import">("");
  return (
    <div className="gs-page">
      <PageHeader
        kicker="Game Studio"
        title="Unity projects"
        description="Edit a game's scene in its real browser build: select, move, tune and place approved assets. Edits are saved to the game's repository and every build (browser and Xbox) applies them."
        actions={
          <div className="n-seg" role="group" aria-label="Add a project">
            <button className={`n-btn is-sm${mode === "link" ? " is-primary" : ""}`} onClick={() => setMode(mode === "link" ? "" : "link")}>Link a repository</button>
            <button className={`n-btn is-sm${mode === "import" ? " is-primary" : ""}`} onClick={() => setMode(mode === "import" ? "" : "import")}>Import a public project</button>
          </div>
        }
      />
      {mode === "link" ? <LinkForm onDone={(p) => navigate(`/gamestudio/${p.id}`)} /> : null}
      {mode === "import" ? <ImportForm onDone={(p) => navigate(`/gamestudio/${p.id}`)} /> : null}
      {list.loading ? <Loading label="Loading projects" /> : list.error ? <LoadError message={list.error} onRetry={list.reload} /> : (
        (list.data?.projects ?? []).length === 0 ? (
          <EmptyState title="No Game Studio projects yet" detail="Link a Unity repository NOVA already builds, or import a public Unity project into a private copy." />
        ) : (
          <ul className="gs-projects" data-testid="gs-projects">
            {(list.data?.projects ?? []).map((p) => (
              <li key={p.id}>
                <button className="n-tile gs-project" onClick={() => navigate(`/gamestudio/${p.id}`)}>
                  <strong>{p.name}</strong>
                  <span>{p.repo} · {p.branch}</span>
                  <span className="gs-muted">{p.origin?.kind === "imported" ? `Imported from ${p.origin.upstream || "a public repository"}` : "Linked"}
                    {p.origin?.status && p.origin.status !== "ready" ? ` · ${p.origin.status}` : ""}{p.build_id ? " · preview ready" : " · no preview build yet"}</span>
                </button>
              </li>
            ))}
          </ul>
        )
      )}
    </div>
  );
}

function Field({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) {
  return (
    <label className="gs-field">
      <span>{label}</span>
      {children}
      {hint ? <small className="gs-muted">{hint}</small> : null}
    </label>
  );
}

function LinkForm({ onDone }: { onDone: (p: StudioProject) => void }) {
  const [name, setName] = useState("");
  const [repo, setRepo] = useState("");
  const [branch, setBranch] = useState("main");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      onDone(await studioApi.link(name, repo.trim(), branch.trim()));
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <form className="n-panel gs-form" onSubmit={submit} aria-label="Link a repository">
      <Field label="Project name"><input className="n-control" value={name} onChange={(e) => setName(e.target.value)} required maxLength={80} /></Field>
      <Field label="Repository" hint="owner/name of a Unity project NOVA builds (it needs nova-unity.yml)"><input className="n-control" value={repo} onChange={(e) => setRepo(e.target.value)} placeholder="owner/game" required /></Field>
      <Field label="Branch"><input className="n-control" value={branch} onChange={(e) => setBranch(e.target.value)} required /></Field>
      {error ? <p className="gs-error" role="alert">{error}</p> : null}
      <button className="n-btn is-primary" disabled={busy}>{busy ? "Linking…" : "Link"}</button>
    </form>
  );
}

function ImportForm({ onDone }: { onDone: (p: StudioProject) => void }) {
  const [b, setB] = useState({ name: "Boat Attack", url: "https://github.com/Unity-Technologies/BoatAttack", ref: "release/6000.3", repo_name: "boat-attack-studio", game: "Boat Attack" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const set = (k: keyof typeof b) => (e: React.ChangeEvent<HTMLInputElement>) => setB({ ...b, [k]: e.target.value });
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      onDone(await studioApi.importPublic(b));
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <form className="n-panel gs-form" onSubmit={submit} aria-label="Import a public project">
      <p className="gs-muted">NOVA checks the licence, creates a private repository in your GitHub account and copies the project there with a one-time GitHub job. The original repository is only read.</p>
      <Field label="Project name"><input className="n-control" value={b.name} onChange={set("name")} required /></Field>
      <Field label="Public repository URL"><input className="n-control" value={b.url} onChange={set("url")} required /></Field>
      <Field label="Branch, tag or commit"><input className="n-control" value={b.ref} onChange={set("ref")} required /></Field>
      <Field label="New private repository name"><input className="n-control" value={b.repo_name} onChange={set("repo_name")} required /></Field>
      <Field label="Game title"><input className="n-control" value={b.game} onChange={set("game")} required /></Field>
      {error ? <p className="gs-error" role="alert">{error}</p> : null}
      <button className="n-btn is-primary" disabled={busy}>{busy ? "Importing…" : "Import"}</button>
    </form>
  );
}

/* ---------- workspace ---------- */

type Tab = "scene" | "assets" | "history" | "builds" | "ask" | "settings";
const TABS: [Tab, string][] = [["scene", "Scene"], ["assets", "Assets"], ["history", "History"], ["builds", "Builds"], ["ask", "Ask NOVA"], ["settings", "Settings"]];
const TOOLS = [["move", "Move"], ["rotate", "Rotate"], ["scale", "Scale"]] as const;

function nextStudioId(p: StudioProject | null, taken: Set<string>): string {
  let n = 1;
  for (const s of p?.state.spawned ?? []) n = Math.max(n, Number(s.id.slice(7)) + 1 || n);
  while (taken.has(`studio:${n}`)) n += 1;
  return `studio:${n}`;
}

function Workspace({ id }: { id: number }) {
  const [project, setProject] = useState<StudioProject | null>(null);
  const [loadError, setLoadError] = useState("");
  const [tab, setTab] = useState<Tab>("scene");
  const [notice, setNotice] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  const [conflict, setConflict] = useState<{ remote?: number; message: string } | null>(null);
  const [busy, setBusy] = useState("");
  // preview
  const frame = useRef<HTMLIFrameElement>(null);
  const [link, setLink] = useState("");
  const [runKey, setRunKey] = useState(0);
  const bridge = useGameBridge(frame, `${id}:${runKey}:${link}`);
  const [hello, setHello] = useState<Hello | null>(null);
  const [nodes, setNodes] = useState<SceneNode[]>([]);
  const [selected, setSelected] = useState("");
  const [inspected, setInspected] = useState<Inspected | null>(null);
  const [tool, setTool] = useState("move");
  const [editing, setEditing] = useState(true);
  const taken = useRef(new Set<string>());

  const load = useCallback(async () => {
    try {
      setProject(await studioApi.project(id));
      setLoadError("");
    } catch (e) {
      setLoadError(errorMessage(e));
    }
  }, [id]);
  useEffect(() => { void load(); }, [load]);

  const say = (text: string, tone: "ok" | "bad" = "ok") => setNotice({ text, tone });

  const refreshScene = useCallback(async () => {
    try {
      setNodes(await bridge.studio<SceneNode[]>("hierarchy"));
    } catch (e) {
      say(errorMessage(e), "bad");
    }
  }, [bridge]);

  const inspect = useCallback(async (oid: string) => {
    setSelected(oid);
    if (!oid) { setInspected(null); return; }
    try {
      setInspected(await bridge.studio<Inspected>("inspect", oid));
    } catch (e) {
      setInspected(null);
      say(errorMessage(e), "bad");
    }
  }, [bridge]);

  // The game is ready: push the unsaved state (the build carries the saved one), switch on edit mode, read the scene.
  useEffect(() => {
    if (!bridge.ready || !link || !project) return;
    let cancelled = false;
    (async () => {
      try {
        let h = await bridge.studio<Hello>("hello");
        await bridge.studio("load", project.state);
        h = await bridge.studio<Hello>(editing ? "enable" : "mode", ...(editing ? [] : ["play"]));
        if (cancelled) return;
        setHello(h);
        await bridge.studio("tool", tool);
        await refreshScene();
      } catch (e) {
        if (!cancelled) say(`This build has no Game Studio bridge (${errorMessage(e)}). Build it again from the Builds tab.`, "bad");
      }
    })();
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [bridge.ready, link]);

  /** Records an edit already applied in the game. A refusal (protected category, invalid value) puts the game back. */
  const record = useCallback(async (op: StudioOp, revert?: LiveCommand) => {
    try {
      const r = await studioApi.op(id, op);
      setProject(r.project);
      return r;
    } catch (e) {
      if (revert) await bridge.studio(revert[0], ...revert.slice(1)).catch(() => undefined);
      say(e instanceof ApiError && e.status === 423 ? `Protected: ${e.message}` : errorMessage(e), "bad");
      return null;
    }
  }, [bridge, id]);

  const runLive = useCallback(async (r: OpResult | null) => {
    if (!r) return;
    setProject(r.project);
    const cmd = r.live;
    if (!cmd || !link) return;
    if (cmd[0] === "reload") {
      setRunKey((k) => k + 1);     // the effect above pushes the whole state again once the game is back
      return;
    }
    try {
      await bridge.studio(cmd[0], ...cmd.slice(1));
      if (cmd[0] === "spawn" || cmd[0] === "duplicate") {
        const v = (r.op.value as Transform | undefined);
        if (v) await bridge.studio("transform", cmd[2], v);
      }
      await refreshScene();
      if (selected) await inspect(selected);
    } catch (e) {
      say(errorMessage(e), "bad");
    }
  }, [bridge, link, refreshScene, inspect, selected]);

  // Events from the game: a tap that selects, a handle drag that moves.
  useEffect(() => bridge.onStudio(async (d) => {
    if (d.kind === "selected") await inspect(String(d.id || ""));
    else if (d.kind === "transformed" && d.id) {
      const oid = String(d.id);
      await record({ kind: "transform", id: oid, value: d.value, previous: d.previous, category: "world" }, ["transform", oid, d.previous]);
      if (oid === selected) await inspect(oid);
    }
  }), [bridge, inspect, record, selected]);

  const start = async () => {
    if (!project?.build_id) return;
    try {
      const r = await studioApi.liveLink(project.build_id);
      setLink(r.url);
      setRunKey((k) => k + 1);
    } catch (e) {
      say(errorMessage(e), "bad");
    }
  };

  const setProp = async (def: PropDef, value: Value) => {
    if (!selected) return;
    try {
      const r = await bridge.studio<{ previous: Value; value: Value }>("set", selected, def.key, value);
      await record({ kind: "prop", id: selected, key: def.key, value: r.value, previous: r.previous, category: def.category },
        ["set", selected, def.key, r.previous]);
      await inspect(selected);
    } catch (e) {
      say(errorMessage(e), "bad");
    }
  };

  const setTransform = async (part: keyof Transform, axis: number, v: number) => {
    if (!selected || !inspected?.transform) return;
    const cur = (inspected.transform[part] ?? [0, 0, 0]).slice() as Vec3;
    cur[axis] = v;
    try {
      const r = await bridge.studio<{ previous: Transform; value: Transform }>("transform", selected, { [part]: cur });
      await record({ kind: "transform", id: selected, value: { [part]: r.value[part] }, previous: { [part]: r.previous[part] }, category: "world" },
        ["transform", selected, r.previous]);
      await inspect(selected);
    } catch (e) {
      say(errorMessage(e), "bad");
    }
  };

  const toggleActive = async () => {
    if (!selected || inspected?.active === undefined) return;
    const on = !inspected.active;
    try {
      const r = await bridge.studio<{ previous: boolean; value: boolean }>("active", selected, on);
      await record({ kind: "active", id: selected, value: r.value, previous: r.previous }, ["active", selected, r.previous]);
      await refreshScene();
      await inspect(selected);
    } catch (e) {
      say(errorMessage(e), "bad");
    }
  };

  const duplicate = async () => {
    if (!selected || selected === "@render") return;
    const nid = nextStudioId(project, taken.current);
    taken.current.add(nid);
    try {
      await bridge.studio("duplicate", selected, nid);
      const info = await bridge.studio<Inspected>("inspect", nid);
      const r = await record({ kind: "spawn", id: nid, source: selected, value: info.transform }, ["destroy", nid]);
      if (r) { await refreshScene(); await inspect(nid); }
    } catch (e) {
      say(errorMessage(e), "bad");
    }
  };

  const remove = async () => {
    if (!selected || selected === "@render") return;
    const oid = selected;
    try {
      await bridge.studio("delete", oid);
      const r = await record({ kind: "delete", id: oid }, ["restore", oid]);
      if (r) { setSelected(""); setInspected(null); await refreshScene(); }
    } catch (e) {
      say(errorMessage(e), "bad");
    }
  };

  const place = async (assetKey: string) => {
    if (!link) { say("Start the preview first: assets are placed in the running game.", "bad"); return; }
    const nid = nextStudioId(project, taken.current);
    taken.current.add(nid);
    try {
      await bridge.studio("spawn", assetKey, nid);
      const info = await bridge.studio<Inspected>("inspect", nid);
      const r = await record({ kind: "spawn", id: nid, asset: assetKey, value: info.transform }, ["destroy", nid]);
      if (r) { await refreshScene(); await inspect(nid); setTab("scene"); say(`${info.name} placed in front of the camera.`); }
    } catch (e) {
      say(errorMessage(e), "bad");
    }
  };

  const undo = async () => { try { await runLive(await studioApi.undo(id)); } catch (e) { say(errorMessage(e), "bad"); } };
  const redo = async () => { try { await runLive(await studioApi.redo(id)); } catch (e) { say(errorMessage(e), "bad"); } };

  const save = async (force = false) => {
    setBusy("save");
    try {
      const r = await studioApi.save(id, "", force);
      setProject(r.project);
      setConflict(null);
      say(`Saved revision ${r.revision} to GitHub (${shortSha(r.commit)}). The next build includes it.`);
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) setConflict({ message: e.message });
      else say(errorMessage(e), "bad");
    } finally {
      setBusy("");
    }
  };

  const pull = async () => {
    setBusy("pull");
    try {
      await runLive(await studioApi.pull(id));
      setConflict(null);
      say("Loaded the version saved on GitHub. Undo brings your edits back.");
    } catch (e) {
      say(errorMessage(e), "bad");
    } finally {
      setBusy("");
    }
  };

  const changeMode = async (edit: boolean) => {
    setEditing(edit);
    if (!link) return;
    try {
      setHello(await bridge.studio<Hello>("mode", edit ? "edit" : "play"));
      if (edit) await refreshScene();
    } catch (e) {
      say(errorMessage(e), "bad");
    }
  };

  const changeTool = async (t: string) => {
    setTool(t);
    if (link) await bridge.studio("tool", t).catch((e) => say(errorMessage(e), "bad"));
  };

  if (loadError) return <div className="gs-page"><LoadError message={loadError} onRetry={load} /></div>;
  if (!project) return <Loading label="Opening the project" />;
  const importing = project.origin?.kind === "imported" && project.origin.status !== "ready";

  return (
    <div className="gs-work" data-testid="gs-workspace">
      <header className="gs-bar n-panel">
        <button className="n-btn is-ghost is-sm" onClick={() => navigate("/gamestudio")} aria-label="All projects">←</button>
        <div className="gs-title">
          <strong>{project.name}</strong>
          <span className="gs-muted">{project.repo} · {project.branch} · rev {project.state.revision}{project.dirty ? " · unsaved edits" : " · saved"}</span>
        </div>
        <div className="gs-actions">
          <button className="n-btn is-sm" onClick={undo} disabled={!project.can_undo} data-testid="gs-undo">Undo</button>
          <button className="n-btn is-sm" onClick={redo} disabled={!project.can_redo} data-testid="gs-redo">Redo</button>
          <button className="n-btn is-sm is-primary" onClick={() => save(false)} disabled={!project.dirty || busy === "save"} data-testid="gs-save">
            {busy === "save" ? "Saving…" : "Save"}
          </button>
        </div>
      </header>
      {notice ? (
        <div className={`gs-notice ${notice.tone === "bad" ? "is-bad" : "is-ok"}`} role={notice.tone === "bad" ? "alert" : "status"}>
          <span>{notice.text}</span>
          <button className="n-btn is-ghost is-sm" onClick={() => setNotice(null)} aria-label="Dismiss">×</button>
        </div>
      ) : null}
      {conflict ? (
        <div className="gs-notice is-bad" role="alertdialog" aria-label="Save conflict" data-testid="gs-conflict">
          <span>{conflict.message}</span>
          <span className="gs-actions">
            <button className="n-btn is-sm" onClick={pull} disabled={busy === "pull"}>Load GitHub's version</button>
            <button className="n-btn is-sm" onClick={() => save(true)}>Keep mine (overwrite)</button>
            <button className="n-btn is-ghost is-sm" onClick={() => setConflict(null)}>Cancel</button>
          </span>
        </div>
      ) : null}
      {importing ? <ImportStatus project={project} onChange={setProject} /> : null}
      {!importing ? <Director project={project} /> : null}
      {!importing ? <NativeHost project={project} /> : null}

      <div className="gs-main">
        <section className="gs-stage n-panel" aria-label="Browser preview (optional)">
          <div className="gs-stagebar">
            <div className="n-seg" role="group" aria-label="Mode">
              <button className={`n-btn is-sm${editing ? " is-primary" : ""}`} onClick={() => changeMode(true)} aria-pressed={editing}>Edit</button>
              <button className={`n-btn is-sm${!editing ? " is-primary" : ""}`} onClick={() => changeMode(false)} aria-pressed={!editing}>Play</button>
            </div>
            <div className="n-seg" role="group" aria-label="Tool">
              {TOOLS.map(([t, label]) => (
                <button key={t} className={`n-btn is-sm${tool === t ? " is-primary" : ""}`} onClick={() => changeTool(t)} aria-pressed={tool === t} disabled={!editing}>{label}</button>
              ))}
            </div>
            {link ? <button className="n-btn is-ghost is-sm" onClick={() => { setLink(""); setHello(null); setNodes([]); }}>Stop</button> : null}
          </div>
          <div className="gs-screen">
            {link ? (
              <iframe
                key={runKey}
                ref={frame}
                className="gs-frame"
                title={`${project.name} preview`}
                src={link}
                sandbox="allow-scripts allow-pointer-lock"
                allow="gamepad *; autoplay *; fullscreen *"
                data-testid="gs-frame"
              />
            ) : (
              <div className="gs-placeholder">
                {project.build_id ? (
                  <button className="n-btn is-primary" onClick={start} data-testid="gs-start">Start the preview</button>
                ) : (
                  <p className="gs-muted">Optional browser preview. Native editing happens in Unity on your PC (above) and needs no build. To share a browser version, open <button className="n-btn is-ghost is-sm" onClick={() => setTab("builds")}>Builds</button> → Export browser build (GitHub; a large project like Boat Attack takes up to about 80 minutes the first time).</p>
                )}
              </div>
            )}
          </div>
          {hello?.report?.missing?.length ? (
            <p className="gs-muted gs-report">Saved edits for objects this build does not have: {hello.report.missing.slice(0, 5).join(", ")}{hello.report.missing.length > 5 ? "…" : ""}</p>
          ) : null}
        </section>

        <aside className="gs-side n-panel" aria-label="Game Studio panels">
          <nav className="n-tabs gs-tabs" role="tablist">
            {TABS.map(([t, label]) => (
              <button key={t} role="tab" aria-selected={tab === t} className={tab === t ? "is-active" : ""} onClick={() => setTab(t)} data-testid={`gs-tab-${t}`}>{label}</button>
            ))}
          </nav>
          <div className="gs-panel">
            {tab === "scene" ? (
              <ScenePanel
                running={!!link && bridge.ready}
                nodes={nodes}
                selected={selected}
                inspected={inspected}
                onSelect={async (oid) => { await bridge.studio("select", oid).catch(() => undefined); await inspect(oid); }}
                onRefresh={refreshScene}
                onProp={setProp}
                onTransform={setTransform}
                onActive={toggleActive}
                onDuplicate={duplicate}
                onDelete={remove}
                onFocus={() => selected && bridge.studio("focus", selected).catch((e) => say(errorMessage(e), "bad"))}
              />
            ) : null}
            {tab === "assets" ? <AssetsPanel project={project} onPlace={place} onAdded={(t) => say(t)} /> : null}
            {tab === "history" ? <HistoryPanel project={project} onRestore={async (cid) => { try { await runLive(await studioApi.restore(id, cid)); say("Checkpoint restored (undo reverses it)."); } catch (e) { say(errorMessage(e), "bad"); } }} /> : null}
            {tab === "builds" ? <BuildsPanel project={project} onBuilt={load} /> : null}
            {tab === "ask" ? <AskPanel project={project} selected={selected} /> : null}
            {tab === "settings" ? <SettingsPanel project={project} onChange={setProject} /> : null}
          </div>
        </aside>
      </div>
    </div>
  );
}

function ImportStatus({ project, onChange }: { project: StudioProject; onChange: (p: StudioProject) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const run = project.origin.import_run;
  const finish = async () => {
    setBusy(true);
    setError("");
    try {
      onChange(await studioApi.finishImport(project.id));
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="gs-notice is-ok" role="status" data-testid="gs-import">
      <span>
        Importing {project.origin.upstream} ({project.origin.licence?.name || "licence checked"}). GitHub copies the project once;
        {run?.url ? <> <a href={run.url} target="_blank" rel="noreferrer">follow the job</a>.</> : " this takes a few minutes."}
        {error ? <strong> {error}</strong> : null}
      </span>
      <button className="n-btn is-sm" onClick={finish} disabled={busy}>{busy ? "Checking…" : "Finish import"}</button>
    </div>
  );
}

/* ---------- scene: hierarchy + inspector ---------- */

function num(v: unknown): number { return typeof v === "number" && Number.isFinite(v) ? v : 0; }

function ScenePanel(p: {
  running: boolean; nodes: SceneNode[]; selected: string; inspected: Inspected | null;
  onSelect: (id: string) => void; onRefresh: () => void; onProp: (d: PropDef, v: Value) => void;
  onTransform: (part: keyof Transform, axis: number, v: number) => void; onActive: () => void;
  onDuplicate: () => void; onDelete: () => void; onFocus: () => void;
}) {
  const [q, setQ] = useState("");
  const shown = useMemo(() => {
    const s = q.trim().toLowerCase();
    return s ? p.nodes.filter((n) => n.name.toLowerCase().includes(s)) : p.nodes;
  }, [p.nodes, q]);
  if (!p.running) return <p className="gs-muted">Start the preview to see the scene. Tap an object in the game or pick it here.</p>;
  const ins = p.inspected;
  const byCat = new Map<string, PropDef[]>();
  for (const d of ins?.props ?? []) byCat.set(d.category, [...(byCat.get(d.category) ?? []), d]);
  return (
    <div className="gs-scene">
      <div className="gs-tree">
        <div className="gs-row">
          <input className="n-control" placeholder="Find an object" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Find an object" />
          <button className="n-btn is-ghost is-sm" onClick={p.onRefresh}>Refresh</button>
        </div>
        <ul role="tree" aria-label="Scene hierarchy" data-testid="gs-hierarchy">
          {shown.slice(0, 600).map((n) => (
            <li key={n.id} role="treeitem" aria-selected={n.id === p.selected}>
              <button className={`gs-node${n.id === p.selected ? " is-selected" : ""}${n.active ? "" : " is-off"}`}
                style={{ paddingInlineStart: `${8 + Math.min(n.depth, 12) * 12}px` }} onClick={() => p.onSelect(n.id)}>
                <span>{n.name}</span>
                {n.kinds.length ? <small className="gs-muted">{n.kinds.join(" · ")}</small> : null}
              </button>
            </li>
          ))}
        </ul>
      </div>
      {ins ? (
        <div className="gs-inspector" data-testid="gs-inspector">
          <div className="gs-row">
            <strong>{ins.name}</strong>
            {ins.created ? <span className="n-chip">placed in Game Studio</span> : null}
          </div>
          {ins.id !== "@render" ? (
            <div className="gs-row gs-wrap">
              <button className="n-btn is-sm" onClick={p.onFocus}>Focus</button>
              <button className="n-btn is-sm" onClick={p.onActive}>{ins.active ? "Hide" : "Show"}</button>
              <button className="n-btn is-sm" onClick={p.onDuplicate}>Duplicate</button>
              <button className="n-btn is-sm" onClick={p.onDelete}>Delete</button>
            </div>
          ) : null}
          {ins.transform ? (
            <fieldset className="gs-group">
              <legend>Transform</legend>
              {(["p", "r", "s"] as const).map((part) => (
                <div className="gs-vec" key={part}>
                  <span>{part === "p" ? "Position" : part === "r" ? "Rotation" : "Scale"}</span>
                  {[0, 1, 2].map((axis) => (
                    <NumberInput key={axis} label={`${part}${"xyz"[axis]}`} value={num(ins.transform?.[part]?.[axis])} step={part === "r" ? 5 : 0.1}
                      onCommit={(v) => p.onTransform(part, axis, v)} />
                  ))}
                </div>
              ))}
            </fieldset>
          ) : null}
          {[...byCat.entries()].map(([cat, defs]) => (
            <fieldset className="gs-group" key={cat}>
              <legend>{cat}</legend>
              {defs.map((d) => <PropInput key={d.key} def={d} onCommit={(v) => p.onProp(d, v)} />)}
            </fieldset>
          ))}
          {!ins.props.length && !ins.transform ? <p className="gs-muted">Nothing on this object is editable yet. Ask NOVA to expose its settings.</p> : null}
        </div>
      ) : <p className="gs-muted">Select an object to edit it.</p>}
    </div>
  );
}

function NumberInput({ label, value, step, min, max, onCommit }: { label: string; value: number; step?: number; min?: number; max?: number; onCommit: (v: number) => void }) {
  const [text, setText] = useState(String(Math.round(value * 1000) / 1000));
  useEffect(() => setText(String(Math.round(value * 1000) / 1000)), [value]);
  const commit = () => {
    const v = Number(text);
    if (Number.isFinite(v) && v !== value) onCommit(v);
    else setText(String(Math.round(value * 1000) / 1000));
  };
  return (
    <input className="n-control gs-num" aria-label={label} inputMode="decimal" value={text} step={step} min={min} max={max}
      onChange={(e) => setText(e.target.value)} onBlur={commit} onKeyDown={(e) => { if (e.key === "Enter") commit(); }} />
  );
}

function PropInput({ def, onCommit }: { def: PropDef; onCommit: (v: Value) => void }) {
  const v = def.value;
  let control: React.ReactNode;
  if (def.type === "bool") {
    control = <input type="checkbox" checked={!!v} onChange={(e) => onCommit(e.target.checked)} aria-label={def.label} />;
  } else if (def.options?.length) {
    control = (
      <select className="n-control" value={String(v)} onChange={(e) => onCommit(e.target.value)} aria-label={def.label}>
        {def.options.map((o) => <option key={o} value={o}>{o}</option>)}
      </select>
    );
  } else if (def.type === "color" && Array.isArray(v)) {
    const hex = "#" + (v as number[]).slice(0, 3).map((c) => Math.round(Math.max(0, Math.min(1, c)) * 255).toString(16).padStart(2, "0")).join("");
    control = <input type="color" value={hex} aria-label={def.label} onChange={(e) => {
      const h = e.target.value;
      onCommit([1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255).concat([(v as number[])[3] ?? 1]));
    }} />;
  } else if (Array.isArray(v)) {
    control = <span className="gs-vec">{(v as number[]).map((x, i) => (
      <NumberInput key={i} label={`${def.label} ${i + 1}`} value={x} onCommit={(n) => { const c = (v as number[]).slice(); c[i] = n; onCommit(c); }} />
    ))}</span>;
  } else if (typeof v === "number" && def.min !== undefined && def.max !== undefined) {
    control = (
      <span className="gs-slider">
        <input type="range" min={def.min} max={def.max} step={def.step || (def.max - def.min) / 100} value={v} aria-label={def.label}
          onChange={() => undefined} onPointerUp={(e) => onCommit(Number((e.target as HTMLInputElement).value))}
          onKeyUp={(e) => onCommit(Number((e.target as HTMLInputElement).value))} />
        <NumberInput label={def.label} value={v} min={def.min} max={def.max} onCommit={onCommit} />
      </span>
    );
  } else if (typeof v === "number") {
    control = <NumberInput label={def.label} value={v} step={def.step} onCommit={onCommit} />;
  } else {
    control = <input className="n-control" defaultValue={String(v ?? "")} aria-label={def.label} onBlur={(e) => e.target.value !== String(v ?? "") && onCommit(e.target.value)} />;
  }
  return (
    <label className="gs-prop">
      <span title={def.key}>{def.label}</span>
      {control}
    </label>
  );
}

/* ---------- assets ---------- */

function AssetsPanel({ project, onPlace, onAdded }: { project: StudioProject; onPlace: (key: string) => void; onAdded: (t: string) => void }) {
  const defs = useAsync(() => studioApi.defs(project.id), [project.id]);
  const lib = useAsync(() => studioApi.library(), []);
  const [cat, setCat] = useState("");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const approved = defs.data?.defs.assets ?? [];
  const have = new Set(approved.map((a) => a.library_id).filter(Boolean));
  const items = (lib.data?.items ?? []).filter((i) => !cat || (i.group || i.category) === cat);
  const cats = [...new Set((lib.data?.items ?? []).map((i) => i.group || i.category))];
  const add = async (item: LibraryItem) => {
    setBusy(item.id);
    setError("");
    try {
      const r = await studioApi.addAsset(project.id, item.id);
      onAdded(`${item.title} added to the game (${r.files.length} files, commit ${shortSha(r.commit)}). It can be placed after the next browser build.`);
      defs.reload();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy("");
    }
  };
  return (
    <div className="gs-assets">
      <h3>In this game</h3>
      {defs.loading ? <Loading label="Reading the game's assets" /> : defs.error ? <LoadError message={defs.error} onRetry={defs.reload} /> : (
        approved.length ? (
          <ul className="gs-grid" data-testid="gs-approved">
            {approved.map((a) => (
              <li key={a.key} className="n-tile gs-asset">
                {a.thumbnail ? <img src={`/autopilot/api/studio/library/thumbs/${a.thumbnail}`} alt="" loading="lazy" /> : <span className="gs-thumb">{a.category || "asset"}</span>}
                <strong>{a.label}</strong>
                <small className="gs-muted">{a.licence || "project asset"}</small>
                <button className="n-btn is-sm is-primary" onClick={() => onPlace(a.key)}>Place</button>
              </li>
            ))}
          </ul>
        ) : <p className="gs-muted">No approved assets yet. Add some from the collection below.</p>
      )}
      <h3>{lib.data?.name || "Collection"}</h3>
      {lib.data ? <p className="gs-muted">{lib.data.description}</p> : null}
      {lib.data?.style_rule ? <p className="gs-muted">{lib.data.style_rule}</p> : null}
      {error ? <p className="gs-error" role="alert">{error}</p> : null}
      <div className="n-seg gs-wrap" role="group" aria-label="Category">
        <button className={`n-btn is-sm${!cat ? " is-primary" : ""}`} onClick={() => setCat("")}>All</button>
        {cats.map((c) => <button key={c} className={`n-btn is-sm${cat === c ? " is-primary" : ""}`} onClick={() => setCat(c)}>{c}</button>)}
      </div>
      {lib.loading ? <Loading label="Loading the collection" /> : lib.error ? <LoadError message={lib.error} onRetry={lib.reload} /> : (
        <ul className="gs-grid" data-testid="gs-library">
          {items.map((i) => (
            <li key={i.id} className="n-tile gs-asset">
              {i.thumbnail ? <img src={`/autopilot/api/studio/library/thumbs/${i.thumbnail}`} alt="" loading="lazy" /> : <span className="gs-thumb">{i.group || i.category}</span>}
              <strong>{i.title}</strong>
              <small className="gs-muted">{i.author} · {i.licence}{i.style ? ` · ${i.style}` : ""}{i.bytes ? ` · ${(i.bytes / 1e6).toFixed(1)} MB` : ""}</small>
              <a className="gs-muted" href={i.page} target="_blank" rel="noreferrer">Source</a>
              <button className="n-btn is-sm" disabled={have.has(i.id) || !!busy} onClick={() => add(i)}>
                {have.has(i.id) ? "Added" : busy === i.id ? "Adding…" : "Add to game"}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/* ---------- history, builds, AI, settings ---------- */

function opLabel(op: StudioOp): string {
  switch (op.kind) {
    case "transform": return `Moved ${op.id}`;
    case "prop": return `${op.key} on ${op.id}`;
    case "active": return `${op.value ? "Showed" : "Hid"} ${op.id}`;
    case "spawn": return `Placed ${op.asset || `a copy of ${op.source}`}`;
    case "delete": return `Deleted ${op.id}`;
    case "restore": return `Restored ${op.id}`;
    case "replace": return op.label || "Loaded a whole version";
  }
}

function HistoryPanel({ project, onRestore }: { project: StudioProject; onRestore: (cid: number) => void }) {
  const h = useAsync(() => studioApi.history(project.id), [project.id, project.state.revision, project.can_undo, project.can_redo]);
  if (h.loading) return <Loading label="Loading history" />;
  if (h.error) return <LoadError message={h.error} onRetry={h.reload} />;
  return (
    <div>
      <h3>Edits</h3>
      <ol className="gs-list" reversed data-testid="gs-history">
        {(h.data?.ops ?? []).slice().reverse().slice(0, 200).map((o) => (
          <li key={o.id} className={o.undone ? "is-off" : ""}>{opLabel(o.op)} <small className="gs-muted">{timeAgo(o.created)}{o.undone ? " · undone" : ""}</small></li>
        ))}
      </ol>
      <h3>Saved versions</h3>
      <ul className="gs-list">
        {(h.data?.checkpoints ?? []).slice().reverse().map((c) => (
          <li key={c.id}>
            Revision {c.revision} · {c.message || "saved"} <small className="gs-muted">{shortSha(c.commit)} · {timeAgo(c.created)}</small>
            <button className="n-btn is-ghost is-sm" onClick={() => onRestore(c.id)}>Restore</button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function BuildsPanel({ project, onBuilt }: { project: StudioProject; onBuilt: () => void }) {
  const b = useAsync(() => studioApi.builds(project.id), [project.id]);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const running = (b.data ?? []).some((x) => x.status === "running");
  useEffect(() => {
    if (!running) return;
    const t = window.setInterval(() => { b.reload(); onBuilt(); }, 15000);
    return () => window.clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [running]);
  const build = async (target: "web" | "xbox") => {
    setBusy(target);
    setError("");
    try {
      await studioApi.build(project.id, target);
      b.reload();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy("");
    }
  };
  return (
    <div>
      <p className="gs-muted">Builds run on GitHub Actions in the game's repository (free minutes) and include everything saved. Unsaved edits are not built: save first.</p>
      {project.dirty ? <p className="gs-error">You have unsaved edits.</p> : null}
      <div className="gs-row gs-wrap">
        <button className="n-btn is-sm" onClick={() => build("xbox")} disabled={!!busy || running}>Build for Xbox</button>
        <button className="n-btn is-sm" onClick={() => build("web")} disabled={!!busy || running} data-testid="gs-build-web">Export browser build</button>
        {running ? <button className="n-btn is-ghost is-sm" disabled={!!busy} data-testid="gs-build-cancel" onClick={async () => {
          setBusy("cancel"); setError("");
          try { await studioApi.cancelBuilds(project.id); b.reload(); } catch (e) { setError(errorMessage(e)); } finally { setBusy(""); }
        }}>Cancel build</button> : null}
      </div>
      {error ? <p className="gs-error" role="alert">{error}</p> : null}
      <ul className="gs-list" data-testid="gs-builds">
        {(b.data ?? []).map((x) => (
          <li key={x.id}>
            <strong>{x.target === "web" ? "Browser" : "Xbox"}</strong> · {x.status}{x.status === "running" ? ` for ${Math.max(1, Math.round((Date.now() / 1000 - x.created) / 60))} min` : ""} · {shortSha(x.commit)} <small className="gs-muted">{timeAgo(x.created)}</small>
            {x.status === "running" ? <> · <a href={`https://github.com/${project.repo}/actions`} target="_blank" rel="noreferrer">progress on GitHub</a></> : null}
            {x.facts?.ci?.url ? <> · <a href={x.facts.ci.url} target="_blank" rel="noreferrer">GitHub run</a></> : null}
            {x.facts?.ci?.reason || x.facts?.reason || x.facts?.error ? <div className="gs-muted">{x.facts.ci?.reason || x.facts.reason || x.facts.error}</div> : null}
            {x.target === "xbox" && x.xbox_build_id ? <> · <button className="n-btn is-ghost is-sm" onClick={() => navigate("/xbox")}>Send to the console</button></> : null}
          </li>
        ))}
      </ul>
    </div>
  );
}

function AskPanel({ project, selected }: { project: StudioProject; selected: string }) {
  const reqs = useAsync(() => studioApi.requests(project.id), [project.id]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const send = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const r = await studioApi.request(project.id, selected ? `${text}\n\n(Selected in Game Studio: ${selected})` : text);
      setText("");
      reqs.reload();
      navigate(`/desk/${r.id}`);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div>
      <p className="gs-muted">For changes that need code (new behaviour, new editable settings, imported art). NOVA opens a Service Desk request with this project's context; the agent's change is verified and protected categories stay untouched.</p>
      <form onSubmit={send} className="gs-form">
        <textarea className="n-control" rows={4} value={text} onChange={(e) => setText(e.target.value)} placeholder="e.g. Make the boats' top speed editable here" required aria-label="What should NOVA change?" />
        {error ? <p className="gs-error" role="alert">{error}</p> : null}
        <button className="n-btn is-primary is-sm" disabled={busy || !text.trim()}>{busy ? "Sending…" : "Send to the Service Desk"}</button>
      </form>
      <ul className="gs-list">
        {(reqs.data ?? []).map((r) => (
          <li key={r.id}><button className="n-btn is-ghost is-sm" onClick={() => navigate(`/desk/${r.id}`)}>{r.title}</button> <small className="gs-muted">{r.status} · {timeAgo(r.updated)}</small></li>
        ))}
      </ul>
    </div>
  );
}

function SettingsPanel({ project, onChange }: { project: StudioProject; onChange: (p: StudioProject) => void }) {
  const [cats, setCats] = useState(project.protection?.categories ?? []);
  const [paths, setPaths] = useState((project.protection?.paths ?? []).join("\n"));
  const [stream, setStream] = useState(project.settings.stream ?? { host: "", app: "", enabled: false });
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");
  const run = async (f: () => Promise<StudioProject>, what: string) => {
    setError("");
    setSaved("");
    try {
      onChange(await f());
      setSaved(what);
    } catch (e) {
      setError(errorMessage(e));
    }
  };
  return (
    <div className="gs-settings">
      <h3>Protection</h3>
      <p className="gs-muted">Protected parts cannot be changed in Game Studio or by agents (their change sets are refused).</p>
      <ul className="gs-checks">
        {project.categories.map((c) => (
          <li key={c.key}>
            <label>
              <input type="checkbox" checked={cats.includes(c.key)} onChange={(e) => setCats(e.target.checked ? [...cats, c.key] : cats.filter((x) => x !== c.key))} />
              {c.label} <small className="gs-muted">{(c.paths ?? []).slice(0, 2).join(", ")}</small>
            </label>
          </li>
        ))}
      </ul>
      <Field label="Other protected paths" hint="One per line, e.g. Assets/Scripts/Physics/**">
        <textarea className="n-control" rows={3} value={paths} onChange={(e) => setPaths(e.target.value)} />
      </Field>
      <button className="n-btn is-sm" onClick={() => run(() => studioApi.protection(project.id, { categories: cats, paths: paths.split("\n").map((s) => s.trim()).filter(Boolean) }), "Protection saved.")}>Save protection</button>
      <h3>Preview quality</h3>
      <div className="n-seg" role="group" aria-label="Preview quality">
        {(["low", "balanced", "high"] as const).map((q) => (
          <button key={q} className={`n-btn is-sm${(project.settings.quality ?? "balanced") === q ? " is-primary" : ""}`}
            onClick={() => run(() => studioApi.settings(project.id, { quality: q }), "Quality saved (used by the next build).")}>{q}</button>
        ))}
      </div>
      <h3>Streaming from your PC (optional)</h3>
      <p className="gs-muted">For full quality: Sunshine on your own PC and Moonlight on this device, on your home network. Nothing is exposed to the internet; NOVA only stores the address.</p>
      <Field label="PC address on your network"><input className="n-control" value={stream.host} onChange={(e) => setStream({ ...stream, host: e.target.value })} placeholder="192.168.1.20" /></Field>
      <Field label="App name in Sunshine"><input className="n-control" value={stream.app} onChange={(e) => setStream({ ...stream, app: e.target.value })} /></Field>
      <label className="gs-row"><input type="checkbox" checked={stream.enabled} onChange={(e) => setStream({ ...stream, enabled: e.target.checked })} /> Show the streaming link</label>
      <button className="n-btn is-sm" onClick={() => run(() => studioApi.settings(project.id, { stream }), "Streaming settings saved.")}>Save streaming</button>
      {project.settings.stream?.enabled && project.settings.stream.host ? (
        <p className="gs-muted" data-testid="gs-stream">In Moonlight: add the PC <strong>{project.settings.stream.host}</strong>, then start <strong>{project.settings.stream.app || "Desktop"}</strong>.</p>
      ) : null}
      {error ? <p className="gs-error" role="alert">{error}</p> : null}
      {saved ? <p className="gs-muted" role="status">{saved}</p> : null}
      <h3>Project</h3>
      <button className="n-btn is-ghost is-sm" onClick={async () => { if (window.confirm("Remove this project from Game Studio? The repository is not touched.")) { await studioApi.archive(project.id).catch(() => undefined); navigate("/gamestudio"); } }}>Remove from Game Studio</button>
    </div>
  );
}
