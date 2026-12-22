import { useSyncExternalStore } from "react";
import { api, type Problem } from "./api";
import { usePoll } from "./usePoll";
import { WorkItem } from "./WorkItem";
import { WorkItems } from "./WorkItems";

function subscribe(changed: () => void): () => void {
  addEventListener("hashchange", changed);
  return () => removeEventListener("hashchange", changed);
}

export function App() {
  const hash = useSyncExternalStore(subscribe, () => location.hash);
  const id = /^#\/work-items\/(.+)$/.exec(hash)?.[1];
  const { data: info, problem } = usePoll(api.info);
  return (
    <>
      <header className="top">
        <a href="#/" className="brand">
          Software Factory
        </a>
        {info && (
          <span className="muted" title={info.models.join("\n")}>
            {info.demo ? "Demo: the AI model is fake" : "Real AI models"}
          </span>
        )}
      </header>
      <main>
        {problem && <Trouble problem={problem} />}
        {info && (id ? <WorkItem key={id} id={decodeURIComponent(id)} /> : <WorkItems info={info} />)}
      </main>
    </>
  );
}

export function Trouble({ problem }: { problem: Problem }) {
  return (
    <p className="notice bad" role="alert">
      {problem.message}
    </p>
  );
}
