import { InlineNotification } from "@carbon/react";
import { Renew } from "@carbon/icons-react";
import { api } from "../api/client";
import type { EvidenceFinding, TaskEvidence } from "../api/types";
import { useAsync } from "../hooks";
import { dateTime } from "../utils";
import { Markdown } from "./Markdown";
import { LoadError, Loading } from "./Ui";

/** The five evidence kinds, in reading order. The words are what the owner sees; the ids are the stored values. */
export const EVIDENCE_KINDS: Array<[string, string, string]> = [
  ["observed", "Observed", "Seen directly in REA's output"],
  ["recovered", "Recovered", "Reconstructed by REA from the target"],
  ["inferred", "Inferred", "Concluded by the agent from the evidence"],
  ["assumption", "Assumption", "Not established: check before relying on it"],
  ["decision", "Decision", "The approach chosen for an original implementation"],
];
const KIND_TONE: Record<string, string> = { observed: "ok", recovered: "accent", inferred: "warn", assumption: "bad", decision: "muted" };

function Finding({ f }: { f: EvidenceFinding }) {
  return (
    <article className={`ev-finding is-${f.kind}`} data-testid="evidence-finding">
      <header>
        <span className="ev-id">{f.id}</span>
        <strong>{f.title || "Untitled finding"}</strong>
      </header>
      {f.detail ? <p className="ev-detail">{f.detail}</p> : null}
      {f.evidence.length ? (
        <ul className="ev-cites" aria-label="Evidence">
          {f.evidence.map((c, i) => (
            <li key={i}>
              <span className="ev-cite-head">{c.tool ? <code>{c.tool}</code> : null}{c.ref ? <span>{c.ref}</span> : null}</span>
              {c.excerpt ? <pre className="ev-excerpt">{c.excerpt}</pre> : null}
            </li>
          ))}
        </ul>
      ) : f.kind === "observed" || f.kind === "recovered" ? <p className="ev-warn">No evidence cited.</p> : null}
    </article>
  );
}

function ListBlock({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null;
  return (
    <div className="ev-list">
      <b>{title}</b>
      <ul>{items.map((x, i) => <li key={i}>{x}</li>)}</ul>
    </div>
  );
}

/** Evidence written by an analysis execution, and the REA calls OpenCode really made. */
export function EvidencePane({ id }: { id: number }) {
  const ev = useAsync(() => api.taskEvidence(id), [id]);
  if (ev.loading && !ev.data) return <Loading label="Loading evidence" />;
  if (ev.error || !ev.data) return <LoadError message={ev.error || "No evidence"} onRetry={ev.reload} />;
  const d: TaskEvidence = ev.data;
  const e = d.evidence;
  const calls = d.calls || [];
  const target = d.tools?.analysis?.target || e?.target?.ref || "";
  const empty = !e && !calls.length && !d.documents.length;
  return (
    <div className="ev" data-testid="evidence-pane">
      <section className="n-panel ws-card">
        <div className="nova-sectiontitle">
          <h2>Analysis evidence</h2>
          <span>
            {d.source === "saved" ? `saved copy${d.saved_at ? ` · ${dateTime(d.saved_at)}` : ""}` : "from the workspace"}
            <button type="button" className="n-btn is-ghost is-sm" onClick={ev.reload} aria-label="Reload evidence"><Renew size={14} /></button>
          </span>
        </div>
        {target ? <p className="ev-target"><span>Target</span><code>{target}</code>{e?.target?.kind ? <em>{e.target.kind}</em> : null}</p> : null}
        {e?.question ? <p className="ev-question">{e.question}</p> : null}
        {e?.summary ? <p className="ws-prompt">{e.summary}</p> : null}
        {empty ? (
          <p className="n-empty-line">
            No evidence yet. An analysis execution writes it to <code>.nova/evidence/</code> (never published) and every
            REA call it makes is listed here.
          </p>
        ) : null}
        {e ? (
          <div className="ev-counts" aria-label="Findings by kind">
            {EVIDENCE_KINDS.map(([k, label]) => {
              const n = e.findings.filter((f) => f.kind === k).length;
              return <span key={k} className={`n-chip is-${KIND_TONE[k]}`}>{label} <b>{n}</b></span>;
            })}
          </div>
        ) : null}
      </section>

      {d.problems.length ? (
        <InlineNotification kind="warning" lowContrast title="Evidence needs checking" subtitle={d.problems.join(" · ")} hideCloseButton />
      ) : null}

      <section className="n-panel ws-card" aria-label="REA calls">
        <div className="nova-sectiontitle"><h2>REA calls</h2><span>{calls.length ? `${calls.length} recorded by OpenCode` : "none recorded"}</span></div>
        {calls.length ? (
          <ol className="ev-calls" data-testid="evidence-calls">
            {calls.map((c, i) => (
              <li key={i}>
                <span className={`n-dot is-${c.status === "completed" ? "ok" : c.status === "error" ? "bad" : "warn"}`} />
                <code>{c.tool}</code>
                <span className="ev-call-meta">
                  {c.status}{c.ms != null ? ` · ${(c.ms / 1000).toFixed(1)} s` : ""}{c.output_chars ? ` · ${c.output_chars.toLocaleString()} chars` : ""}
                  {c.run ? ` · run ${c.run}` : ""}
                </span>
                {c.error ? <span className="ev-warn">{c.error}</span> : null}
                {c.input ? <details><summary>Input</summary><pre className="ev-excerpt">{c.input}</pre></details> : null}
              </li>
            ))}
          </ol>
        ) : (
          <p className="n-empty-line">The agent has not called REA in this execution.</p>
        )}
      </section>

      {e && e.findings.length ? (
        <section className="n-panel ws-card" aria-label="Findings">
          <div className="nova-sectiontitle"><h2>Findings</h2><span>{e.findings.length}</span></div>
          {EVIDENCE_KINDS.map(([k, label, hint]) => {
            const rows = e.findings.filter((f) => f.kind === k);
            if (!rows.length) return null;
            return (
              <div key={k} className={`ev-group is-${KIND_TONE[k]}`}>
                <h3><span className={`n-dot is-${KIND_TONE[k]}`} />{label}<small>{hint}</small></h3>
                {rows.map((f) => <Finding key={f.id + f.title} f={f} />)}
              </div>
            );
          })}
        </section>
      ) : null}

      {e && (e.limitations.length || e.unknowns.length || e.recommendations.length || e.tests.length) ? (
        <section className="n-panel ws-card ev-lists">
          <ListBlock title="Limitations" items={e.limitations} />
          <ListBlock title="Open questions" items={e.unknowns} />
          <ListBlock title="Recommendations" items={e.recommendations} />
          <ListBlock title="Tests" items={e.tests.map((t) => `${t.command} — ${t.status || "?"}`)} />
        </section>
      ) : null}

      {d.documents.map((doc) => (
        <details key={doc.name} className="n-panel ws-card ev-doc" open={d.documents.length === 1}>
          <summary>{doc.name}</summary>
          <div className="ev-md"><Markdown text={doc.text} /></div>
        </details>
      ))}

      {!empty ? (
        <details className="n-panel ws-card ev-raw">
          <summary>Raw evidence (JSON)</summary>
          <pre>{JSON.stringify({ evidence: e, problems: d.problems, calls, files: d.files }, null, 2)}</pre>
        </details>
      ) : null}
    </div>
  );
}
