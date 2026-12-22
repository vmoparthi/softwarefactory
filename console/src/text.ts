import type { Artifact, Detail, Stage, StageRun, Summary } from "./api";

const HIDDEN = /(?![\n\t])[\p{Cc}\p{Cf}\p{Co}\p{Cs}\p{Zl}\p{Zp}]/gu;

/** Control and invisible characters, shown as codes. They could make code look harmless. */
export function visible(text: string): string {
  return text.replace(HIDDEN, (c) => `\\u${c.codePointAt(0)!.toString(16).padStart(4, "0")}`);
}

export const STAGES: Stage[] = ["define", "design", "build"];

export function title(word: string): string {
  const text = word.replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function status({ item, stage, needs_you, running }: Summary): {
  text: string;
  kind: "you" | "busy" | "good" | "bad" | "plain";
} {
  if (needs_you) return { text: "Needs you", kind: "you" };
  if (running) return { text: stage ? `Working on ${stage}` : "Starting", kind: "busy" };
  if (item.state === "delivered") return { text: "Delivered", kind: "good" };
  if (item.state === "blocked") return { text: "Stopped early", kind: "bad" };
  return { text: title(item.state), kind: "plain" };
}

export type Progress = "todo" | "now" | "done" | "stopped";

/** A stage that ran before an earlier stage was opened again has to be done again. */
export function progress(runs: StageRun[], summary: Summary): Record<string, Progress> {
  const found: Record<string, Progress> = {};
  for (const run of runs) {
    for (const later of STAGES.slice(STAGES.indexOf(run.stage))) delete found[later];
    const over = !summary.running && !summary.needs_you;
    found[run.stage] = run.state === "passed" ? "done" : over ? "stopped" : "now";
  }
  return Object.fromEntries(STAGES.map((stage) => [stage, found[stage] ?? "todo"]));
}

const ORDER: Artifact["type"][] = [
  "intake.brief",
  "requirements.prd",
  "design.architecture",
  "plan.tasks",
  "code.change",
];

/** What the person is asked about comes from the review, so they see exactly what they approve. */
export function split(detail: Detail): { asked: Detail["artifacts"]; other: Detail["artifacts"] } {
  const refs = new Set(detail.review?.artifact_refs);
  const inOrder = detail.artifacts.toSorted(
    (a, b) => ORDER.indexOf(a.content.type) - ORDER.indexOf(b.content.type),
  );
  return {
    asked: inOrder.filter((artifact) => refs.has(artifact.ref)),
    other: inOrder.filter((artifact) => !refs.has(artifact.ref)),
  };
}
