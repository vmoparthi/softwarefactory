import type { Artifact } from "./api";
import { title } from "./text";

type Of<T extends Artifact["type"]> = Extract<Artifact, { type: T }>;

export const NAMES: Record<Artifact["type"], string> = {
  "intake.brief": "Brief",
  "requirements.prd": "Requirements",
  "design.architecture": "Architecture",
  "plan.tasks": "Plan",
  "code.change": "Code",
};

/** Shows every field, because people approve what they see here. */
export function ArtifactView({ content }: { content: Artifact }) {
  switch (content.type) {
    case "intake.brief":
      return <Brief brief={content} />;
    case "requirements.prd":
      return <Requirements prd={content} />;
    case "design.architecture":
      return <Architecture design={content} />;
    case "plan.tasks":
      return <Plan plan={content} />;
    case "code.change":
      return <Code change={content} />;
  }
}

function Items({ name, items }: { name: string; items: string[] }) {
  if (items.length === 0) return null;
  return (
    <>
      <h3>{name}</h3>
      <ul>
        {items.map((text, index) => (
          <li key={index}>{text}</li>
        ))}
      </ul>
    </>
  );
}

function Brief({ brief }: { brief: Of<"intake.brief"> }) {
  return (
    <>
      <p>{brief.problem}</p>
      <p className="muted">Type of project: {title(brief.project_type)}</p>
      <Items name="Goals" items={brief.goals} />
      <Items name="Not included" items={brief.non_goals} />
      <Items name="For" items={brief.users} />
      <Items
        name="Open questions"
        items={brief.open_questions.map(({ question, answer, answered_by }) =>
          answer ? `${question} ${answer} (${answered_by ?? "unknown"})` : `${question} Not answered`,
        )}
      />
    </>
  );
}

function Requirements({ prd }: { prd: Of<"requirements.prd"> }) {
  return (
    <>
      <p>{prd.summary}</p>
      {prd.stories.map((story) => (
        <article key={story.id}>
          <h3>
            {story.id} <span className="muted">{title(story.priority)}</span>
          </h3>
          <p>
            As {story.as_a}, I want {story.i_want}, so that {story.so_that}
          </p>
          <ul>
            {story.acceptance_criteria.map((criterion) => (
              <li key={criterion.id}>
                <code>{criterion.id}</code> Given {criterion.given}, when {criterion.when}, then{" "}
                {criterion.then}
              </li>
            ))}
          </ul>
        </article>
      ))}
      <Items
        name="Quality goals"
        items={prd.non_functional.map(
          ({ category, requirement, measure }) =>
            `${title(category)}: ${requirement}${measure && ` (${measure})`}`,
        )}
      />
      <Items name="Out of scope" items={prd.out_of_scope} />
      <Items name="Assumptions" items={prd.assumptions} />
    </>
  );
}

function Architecture({ design }: { design: Of<"design.architecture"> }) {
  return (
    <>
      <p>{design.context}</p>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>Component</th>
              <th>What it does</th>
              <th>Technology</th>
              <th>Stories</th>
            </tr>
          </thead>
          <tbody>
            {design.components.map((component) => (
              <tr key={component.id}>
                <td>
                  {component.name} <code>{component.id}</code>
                </td>
                <td>{component.responsibility}</td>
                <td>{component.technology}</td>
                <td>
                  {design.story_coverage
                    .filter(({ components }) => components.includes(component.id))
                    .map(({ story }) => story)
                    .join(", ")}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Items
        name="Risks"
        items={design.risks.map(({ risk, mitigation }) => `${risk} What we do: ${mitigation}`)}
      />
      <p>Expected cost: ${design.monthly_cost_usd} a month</p>
    </>
  );
}

function Plan({ plan }: { plan: Of<"plan.tasks"> }) {
  return (
    <ol>
      {plan.tasks.map((task) => (
        <li key={task.id}>
          <strong>{task.title}</strong> <code>{task.id}</code>
          <div className="muted">
            Stories: {task.stories.join(", ")}. Files: {task.touches.join(", ")}
            {task.depends_on.length > 0 && `. After: ${task.depends_on.join(", ")}`}
          </div>
        </li>
      ))}
    </ol>
  );
}

function Code({ change }: { change: Of<"code.change"> }) {
  return (
    <>
      <p>{change.summary}</p>
      <p className="muted">
        Tasks: {change.tasks.join(", ")}. Stories: {change.stories.join(", ")}.
        {change.branch && ` Branch: ${change.branch}.`}
        {change.head_commit && ` Commit: ${change.head_commit}.`}
      </p>
      <Items
        name="New packages"
        items={change.new_dependencies.map((d) => `${d.name} ${d.version} (${d.licence})`)}
      />
      {change.files.map((file) => (
        <figure key={file.path}>
          <figcaption>
            <code>{file.path}</code>
          </figcaption>
          <pre>{file.content || "(empty file)"}</pre>
        </figure>
      ))}
    </>
  );
}
