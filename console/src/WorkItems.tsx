import { type FormEvent, useState } from "react";
import { Trouble } from "./App";
import { api, type Info, Problem, type Summary } from "./api";
import { status } from "./text";
import { usePoll } from "./usePoll";

const DEMO = "A small Python library that counts the words in a text.";

export function WorkItems({ info }: { info: Info }) {
  const { data: items } = usePoll(api.list);
  return (
    <>
      <NewWorkItem info={info} />
      <section aria-labelledby="items">
        <h2 id="items">Work Items</h2>
        {items?.length === 0 && <p className="muted">Nothing yet. Start one above.</p>}
        <ul className="items">
          {items?.map((summary) => (
            <Row key={summary.item.id} summary={summary} />
          ))}
        </ul>
      </section>
    </>
  );
}

function Row({ summary }: { summary: Summary }) {
  return (
    <li>
      <a href={`#/work-items/${encodeURIComponent(summary.item.id)}`}>
        <span className="name">{summary.item.title}</span>
        <time className="muted" dateTime={summary.item.created_at}>
          {new Date(summary.item.created_at).toLocaleString()}
        </time>
        <Status summary={summary} />
      </a>
    </li>
  );
}

export function Status({ summary }: { summary: Summary }) {
  const { text, kind } = status(summary);
  return <span className={`chip ${kind}`}>{text}</span>;
}

function NewWorkItem({ info }: { info: Info }) {
  const [request, setRequest] = useState(info.demo ? DEMO : "");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<Problem | null>(null);

  async function start(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      const { item } = await api.start(request);
      location.hash = `#/work-items/${encodeURIComponent(item.id)}`;
    } catch (error) {
      setProblem(error as Problem);
      setBusy(false);
    }
  }

  return (
    <form className="card" onSubmit={start}>
      <h1>
        <label htmlFor="request">What should the factory build?</label>
      </h1>
      <textarea
        id="request"
        rows={3}
        maxLength={20000}
        value={request}
        readOnly={info.demo}
        placeholder="A small library that turns text into a URL slug"
        onChange={(event) => setRequest(event.target.value)}
      />
      <p className="muted">
        {info.demo
          ? "The demo always builds this project, with prepared answers and at no cost."
          : "This calls AI models, at the cost of your AWS account. Projects are small Python projects without other packages."}
      </p>
      {problem && <Trouble problem={problem} />}
      <button className="primary" disabled={busy || !request.trim()}>
        {busy ? "Starting…" : "Start"}
      </button>
    </form>
  );
}
