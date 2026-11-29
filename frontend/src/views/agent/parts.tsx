import { useState } from "react";
import { Button, InlineNotification } from "@carbon/react";
import { api } from "../../api/client";
import type { AgentTask, Checkpoint, Delivery } from "../../api/types";
import { Loading, SectionTitle } from "../../components/Ui";
import { RUNNING_STATES as RUNNING } from "../../live";
import { navigate } from "../../router";
import { errorMessage, timeAgo } from "../../utils";

const short7 = (value?: string) => (value ? value.slice(0, 7) : "");

export function CheckpointsCard({
  cps,
  onSave,
  onRestore,
}: {
  cps: { data: { checkpoints: Checkpoint[] } | null; loading: boolean; error: string; reload: () => void };
  onSave: () => void;
  onRestore: (cid: string, label: string) => void;
}) {
  const list = cps.data?.checkpoints ?? [];
  return (
    <>
      <SectionTitle hint={`${list.length} saved`}>Checkpoints</SectionTitle>
      <div className="nova-row">
        <Button kind="ghost" size="sm" onClick={onSave}>
          Save checkpoint now
        </Button>
      </div>
      {cps.loading && !cps.data ? <Loading label="Loading checkpoints" /> : null}
      {cps.error ? <p className="nova-note">Checkpoints unavailable: {cps.error}</p> : null}
      {list.length ? (
        <ul className="nova-checkpoints">
          {list.map((checkpoint, index) => (
            <li key={checkpoint.id} className={index === 0 ? "is-current" : undefined}>
              <span>
                <b>{checkpoint.label}</b>
                <small>
                  {index === 0 ? "current" : timeAgo(checkpoint.created as number | undefined)}
                </small>
              </span>
              {index > 0 ? (
                <Button
                  kind="ghost"
                  size="sm"
                  onClick={() => onRestore(checkpoint.id, checkpoint.label)}
                >
                  Restore
                </Button>
              ) : null}
            </li>
          ))}
        </ul>
      ) : (
        <p className="nova-note">A checkpoint is saved automatically after every run.</p>
      )}
    </>
  );
}

export function DeliveryCard({
  task,
  data,
  onReview,
  onRecheck,
}: {
  task: AgentTask;
  data: Delivery;
  onReview: () => void;
  onRecheck?: () => void;
}) {
  const stages = data.stages ?? [];
  const st = Object.fromEntries(stages.map((x) => [x.key, x.status])) as Record<string, string>;
  const pr = data.pr ?? null;
  const prName = pr ? `PR #${pr.number}` : "the pull request";
  const inst = data.installed ? short7(data.installed) : "an unrecorded version";
  const active = RUNNING.has(String(task.state));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const publish = async () => {
    if (!window.confirm("Create or update the draft pull request with this task's changes?\n\nThis does not merge or install anything.")) return;
    setBusy(true);
    setError("");
    try {
      await api.publishTask(task.id);
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy(false);
    }
  };

  const deployLink = (
    <button type="button" className="nova-linkbtn" onClick={() => navigate("release")}>
      Release
    </button>
  );

  let say: React.ReactNode;
  if (st.deployed === "done") {
    say = (
      <>
        Deployed. The server runs a version that includes <code>{short7(data.merge_sha)}</code>.
      </>
    );
  } else if (st.merged === "done" && st.deployed === "untracked") {
    say = (
      <>
        Merged{data.merge_sha ? <> as <code>{short7(data.merge_sha)}</code></> : null}. NOVA does not install this
        repository, so its deployment is not tracked here.
      </>
    );
  } else if (st.merged === "done" && st.deployed === "pending") {
    say = (
      <>
        {prName} is merged (<code>{short7(data.merge_sha)}</code>), but the server still runs {inst}. Merging does not
        install anything: approve the deploy on the {deployLink} page.
      </>
    );
  } else if (st.merged === "done") {
    say = (
      <>
        {prName} is merged (<code>{short7(data.merge_sha)}</code>). The installed version could not be confirmed, so
        deployment is unknown.
      </>
    );
  } else if (st.merged === "failed") {
    say = <>{prName} was closed without merging. The changes are still saved in this task.</>;
  } else if (st.pr === "done") {
    say = (
      <>
        Changes are saved in {prName}
        {pr?.draft ? " (draft)" : ""}
        {data.tracks_deploy ? ". The server ships it after you approve it." : ""} Review the diff, then approve on the{" "}
        {deployLink} page.
      </>
    );
  } else if (st.pr === "unknown") {
    say = <>A pull request is recorded for this task, but GitHub could not confirm its state right now. Nothing is assumed.</>;
  } else if (st.saved === "done") {
    say = <>Changes are saved in this task's workspace. Nothing is on GitHub yet.</>;
  } else {
    say = active ? <>The agent is still working. Changes appear here once a run records them.</> : <>No changes are recorded for this task, so there is nothing to release.</>;
  }

  const details: Record<string, string> = {
    saved: data.branch
      ? data.branch
      : task.files_changed
        ? `${task.files_changed} file${task.files_changed === 1 ? "" : "s"}`
        : "",
    pr: pr ? `#${pr.number}${pr.draft ? " · draft" : ""}` : "",
    review: st.review === "done" && st.merged !== "done" ? "approved" : st.review === "failed" ? "changes requested" : "",
    merged: short7(data.merge_sha),
    deployed:
      st.deployed === "untracked"
        ? "not tracked"
        : data.tracks_deploy && data.installed
          ? `server: ${short7(data.installed)}`
          : "",
  };
  const words: Record<string, string> = { unknown: "not confirmed", skipped: "skipped", failed: "stopped" };

  const prLink =
    pr?.url && /^https:\/\/github\.com\//.test(pr.url) ? (
      <a href={pr.url} target="_blank" rel="noreferrer">
        Review {prName} on GitHub ↗
      </a>
    ) : null;

  return (
    <>
      <p className="nova-delivery-say">{say}</p>
      {prLink ? <div className="nova-row">{prLink}</div> : null}
      <ol className="nova-stepper">
        {stages.map((stage) => {
          let cls = stage.status === "untracked" ? "skipped" : stage.status;
          if (cls === "pending" && !stages.slice(0, stages.indexOf(stage)).some((s) => s.status === "pending")) {
            cls = "current";
          }
          return (
            <li key={stage.key} className={cls}>
              <b>{stage.label}</b>
              <small>{details[stage.key] || words[stage.status] || stage.status}</small>
            </li>
          );
        })}
      </ol>
      <div className="nova-row">
        {st.saved === "done" && st.pr === "pending" && task.can_publish ? (
          <Button kind="primary" size="sm" disabled={busy} onClick={() => void publish()}>
            {busy ? "Preparing…" : "Prepare release (draft PR)"}
          </Button>
        ) : null}
        {pr && st.merged !== "done" && st.merged !== "failed" && task.can_publish ? (
          <Button kind="secondary" size="sm" disabled={busy} onClick={() => void publish()}>
            {busy ? "Updating…" : "Update the PR with the latest changes"}
          </Button>
        ) : null}
        {st.pr === "unknown" ? (
          <Button kind="primary" size="sm" onClick={onRecheck}>
            Check again
          </Button>
        ) : null}
        {st.saved === "done" && st.merged !== "done" ? (
          <Button kind="ghost" size="sm" onClick={onReview}>
            Review changes
          </Button>
        ) : null}
      </div>
      {!task.can_publish && st.pr === "pending" && !active ? (
        <p className="nova-note">
          {task.repo
            ? "Connect GitHub in Projects → GitHub connection to prepare a release."
            : "This task has no repository, so it cannot become a pull request."}
        </p>
      ) : null}
      {data.tracks_deploy && st.deployed !== "done" ? (
        <p className="nova-note">
          Opening or updating a pull request never changes the installed version. The server changes only after a merge
          and your approval of that exact commit.
        </p>
      ) : null}
      {error ? (
        <InlineNotification kind="error" lowContrast title="Release action failed" subtitle={error} hideCloseButton />
      ) : null}
    </>
  );
}
