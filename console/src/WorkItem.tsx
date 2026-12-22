import { useCallback, useState } from "react";
import { Trouble } from "./App";
import { ArtifactView, NAMES } from "./Artifacts";
import { type Action, api, type Detail, type Problem } from "./api";
import { ReviewPanel } from "./Review";
import { progress, split, STAGES, title } from "./text";
import { usePoll } from "./usePoll";
import { Status } from "./WorkItems";

export function WorkItem({ id }: { id: string }) {
  const { data, problem, reload } = usePoll(useCallback(() => api.get(id), [id]));
  return (
    <>
      <a href="#/">← All Work Items</a>
      {problem && problem.status !== 0 && <Trouble problem={problem} />}
      {data && <Page detail={data} reload={reload} />}
    </>
  );
}

function Page({ detail, reload }: { detail: Detail; reload: () => Promise<void> }) {
  const { summary, review } = detail;
  const { asked, other } = split(detail);
  return (
    <>
      <div className="heading">
        <h1>{summary.item.title}</h1>
        <Status summary={summary} />
      </div>
      <p className="intent">{summary.item.intent}</p>
      <Stages detail={detail} />
      {summary.item.state === "blocked" && !summary.running && (
        <StartAgain detail={detail} reload={reload} />
      )}
      {review && (
        <ReviewPanel
          key={review.callback_id}
          workItemId={summary.item.id}
          review={review}
          artifacts={asked}
          reload={reload}
        />
      )}
      {!review && summary.running && (
        <p className="notice" role="status">
          The agents are working. This page updates by itself.
        </p>
      )}
      {other.length > 0 && (
        <section aria-labelledby="documents">
          <h2 id="documents">{review ? "Other documents" : "Documents"}</h2>
          {other.map(({ ref, content }) => (
            <details key={content.type} className="card" data-ref={ref}>
              <summary>{NAMES[content.type]}</summary>
              <ArtifactView content={content} />
            </details>
          ))}
        </section>
      )}
      <History detail={detail} />
      <p className="muted">
        Project and records: <code>{detail.location}</code>
      </p>
    </>
  );
}

const WORDS = { todo: "not started", now: "now", done: "approved", stopped: "stopped here" };

function Stages({ detail }: { detail: Detail }) {
  const state = progress(detail.stage_runs, detail.summary);
  return (
    <ol className="stages" aria-label="Stages">
      {STAGES.map((stage) => (
        <li key={stage} className={state[stage]} aria-current={state[stage] === "now" || undefined}>
          <strong>{title(stage)}</strong>
          <span>{WORDS[state[stage]!]}</span>
        </li>
      ))}
    </ol>
  );
}

function StartAgain({ detail, reload }: { detail: Detail; reload: () => Promise<void> }) {
  const [problem, setProblem] = useState<Problem | null>(null);
  const [busy, setBusy] = useState(false);

  async function start() {
    setBusy(true);
    try {
      await api.startAgain(detail.summary.item.id);
      await reload();
    } catch (error) {
      setProblem(error as Problem);
    }
    setBusy(false);
  }

  return (
    <div className="notice bad">
      <p>{detail.error ?? "This stopped before it was finished."}</p>
      <p>Starting again begins at Define. It keeps the decisions you made.</p>
      {problem && <Trouble problem={problem} />}
      <button onClick={start} disabled={busy}>
        Start again
      </button>
    </div>
  );
}

const DONE: Record<Action, string> = {
  approve: "Approved",
  request_changes: "Asked for changes",
  decide: "Answered",
  reroute: "Sent back",
  reject: "Rejected",
  take_over: "Took over",
};

function History({ detail }: { detail: Detail }) {
  return (
    <section aria-labelledby="history">
      <h2 id="history">History</h2>
      {detail.feedback.length === 0 && <p className="muted">You haven't decided anything yet.</p>}
      <ol className="history">
        {detail.feedback.map(({ id, stage, attempt, response, created_at }) => (
          <li key={id}>
            <strong>
              {DONE[response.action]}
              {response.target_stage && ` to ${title(response.target_stage)}`}
            </strong>{" "}
            at {title(stage)}, try {attempt}{" "}
            <time className="muted" dateTime={created_at}>
              {new Date(created_at).toLocaleTimeString()}
            </time>
            {response.answer && <blockquote>{response.answer}</blockquote>}
            {response.comments.map((comment, index) => (
              <blockquote key={index}>{comment.text}</blockquote>
            ))}
          </li>
        ))}
      </ol>
      {detail.timeline.length > 0 && (
        <details className="card">
          <summary>Every step, with time and tokens</summary>
          <pre>{detail.timeline.join("\n")}</pre>
        </details>
      )}
    </section>
  );
}
