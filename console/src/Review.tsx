import { type FormEvent, useId, useState } from "react";
import { Trouble } from "./App";
import { ArtifactView, NAMES } from "./Artifacts";
import { type Action, type Answer, api, type Detail, type Problem, type Review, type Stage } from "./api";
import { STAGES, title } from "./text";

const HEADINGS = {
  approval: "needs your approval",
  question: "has a question",
  stuck: "is stuck",
} as const;

const BUTTONS: Record<Action, string> = {
  approve: "Approve",
  request_changes: "Ask for changes",
  decide: "Give another answer",
  reroute: "Send back",
  reject: "Reject",
  take_over: "Take over",
};

type Props = {
  workItemId: string;
  review: Review;
  artifacts: Detail["artifacts"];
  reload: () => Promise<void>;
};

export function ReviewPanel({ workItemId, review, artifacts, reload }: Props) {
  const { question, signals } = review;
  return (
    <section className="card review" aria-labelledby="review">
      <h2 id="review">
        {title(review.stage)} {HEADINGS[review.kind]}
      </h2>
      <p>{review.reason}</p>
      <dl className="facts">
        <dt>Try</dt>
        <dd>{review.attempt}</dd>
        {review.ai_score !== null && (
          <>
            <dt>AI reviewer</dt>
            <dd>{Math.round(review.ai_score * 100)} of 100</dd>
          </>
        )}
        {signals && signals.detected_areas.length > 0 && (
          <>
            <dt>Touches</dt>
            <dd>
              {Object.entries(signals.area_details).map(([area, details]) => (
                <div key={area}>
                  {title(area)}: {details.join(", ")}
                </div>
              ))}
            </dd>
          </>
        )}
      </dl>
      {question && (
        <dl className="facts">
          {question.chosen && (
            <>
              <dt>The agent chose</dt>
              <dd>{question.chosen}</dd>
            </>
          )}
          {question.alternatives.length > 0 && (
            <>
              <dt>Other options</dt>
              <dd>{question.alternatives.join(", ")}</dd>
            </>
          )}
        </dl>
      )}
      {review.findings.length > 0 && (
        <>
          <h3>Findings</h3>
          <ul>
            {review.findings.map((finding, index) => (
              <li key={index}>
                {finding.severity === "blocking" && <strong>Must fix: </strong>}
                {finding.message}
                {finding.location && <code> {finding.location}</code>}
              </li>
            ))}
          </ul>
        </>
      )}
      {review.choices.length > 0 && (
        <>
          <h3>Choices the agent made</h3>
          <ul>
            {review.choices.map((choice, index) => (
              <li key={index}>
                {choice.question} <strong>{choice.chosen ?? "Not decided"}</strong>
                {choice.alternatives.length > 0 && (
                  <span className="muted"> (instead of {choice.alternatives.join(", ")})</span>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
      {artifacts.map(({ ref, content }) => (
        <details key={ref} className="card" open>
          <summary>{NAMES[content.type]}</summary>
          <ArtifactView content={content} />
        </details>
      ))}
      <AnswerForm workItemId={workItemId} review={review} reload={reload} />
    </section>
  );
}

function AnswerForm({ workItemId, review, reload }: Omit<Props, "artifacts">) {
  const earlier = STAGES.slice(0, STAGES.indexOf(review.stage));
  const allowed = review.allowed.filter((action) => action !== "reroute" || earlier.length > 0);
  const [action, setAction] = useState<Action | null>(null);
  const [text, setText] = useState("");
  const [target, setTarget] = useState<Stage>(earlier.at(-1) ?? "define");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<Problem | null>(null);
  const field = useId();

  async function send(answer: Partial<Answer> & { action: Action }) {
    setBusy(true);
    try {
      await api.answer(workItemId, { callback_id: review.callback_id, ...answer });
      setProblem(null);
    } catch (error) {
      setProblem(error as Problem);
      setBusy(false);
    }
    await reload(); // shows what happens next, also when someone answered first
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (action === "decide") void send({ action, decision: text });
    else if (action === "reroute") void send({ action, comment: text, target_stage: target });
    else if (action === "reject") void send({ action });
    else if (action) void send({ action, comment: text });
  }

  return (
    <div className="answer">
      {problem && <Trouble problem={problem} />}
      <div className="buttons">
        {allowed.map((choice) =>
          choice === "approve" ? (
            <button key={choice} className="primary" disabled={busy} onClick={() => send({ action: choice })}>
              {review.question?.chosen ? "Accept the agent's choice" : BUTTONS[choice]}
            </button>
          ) : (
            <button
              key={choice}
              disabled={busy}
              aria-expanded={action === choice}
              onClick={() => setAction(action === choice ? null : choice)}
            >
              {BUTTONS[choice]}
            </button>
          ),
        )}
      </div>
      {action && (
        <form onSubmit={submit}>
          {action === "reject" ? (
            <p>This ends the Work Item, and nothing is merged. You can't undo it.</p>
          ) : (
            <>
              {action === "reroute" && (
                <label>
                  Back to
                  <select value={target} onChange={(event) => setTarget(event.target.value as Stage)}>
                    {earlier.map((stage) => (
                      <option key={stage} value={stage}>
                        {title(stage)}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              <label htmlFor={field}>{action === "decide" ? "Your answer" : "What should change?"}</label>
              <textarea
                id={field}
                rows={3}
                maxLength={20000}
                autoFocus
                value={text}
                onChange={(event) => setText(event.target.value)}
              />
            </>
          )}
          <button
            className={action === "reject" ? "danger" : "primary"}
            disabled={busy || (action !== "reject" && !text.trim())}
          >
            {action === "reject" ? "Reject this Work Item" : "Send"}
          </button>
        </form>
      )}
    </div>
  );
}
