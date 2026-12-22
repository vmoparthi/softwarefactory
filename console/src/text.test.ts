import { expect, test } from "vitest";
import type { Detail, StageRun, Summary } from "./api";
import { progress, split, status, visible } from "./text";

function run(stage: StageRun["stage"], state: StageRun["state"]): StageRun {
  return { id: `${stage}-${state}`, org_id: "o", work_item_id: "w", stage, attempt: 1, state };
}

function summary(fields: Partial<Summary>, state: Summary["item"]["state"] = "in_progress") {
  return { item: { state }, stage: null, needs_you: false, running: false, ...fields } as Summary;
}

test("hidden characters are shown, and normal text stays the same", () => {
  expect(visible("if ok\u202e:\u200b\x1b[2J")).toBe("if ok\\u202e:\\u200b\\u001b[2J");
  expect(visible("héllo\n\t日本 🙂")).toBe("héllo\n\t日本 🙂");
});

test("a stage after one that was opened again counts as not started", () => {
  const runs = [run("define", "passed"), run("design", "rerouted"), run("define", "running")];
  expect(progress(runs, summary({ running: true }))).toEqual({
    define: "now",
    design: "todo",
    build: "todo",
  });
});

test("a run that ended early shows where it stopped", () => {
  const runs = [run("define", "passed"), run("design", "stopped")];
  expect(progress(runs, summary({}, "rejected"))).toMatchObject({
    define: "done",
    design: "stopped",
  });
});

test("waiting for a person comes before everything else", () => {
  expect(status(summary({ needs_you: true, running: true })).text).toBe("Needs you");
  expect(status(summary({ running: true, stage: "design" })).text).toBe("Working on design");
  expect(status(summary({}, "blocked")).text).toBe("Stopped early");
});

test("the review shows exactly the artifacts it is about, in the order they are made", () => {
  const code = { ref: "3", content: { type: "code.change" } };
  const plan = { ref: "2", content: { type: "plan.tasks" } };
  const brief = { ref: "1", content: { type: "intake.brief" } };
  const detail = {
    artifacts: [code, plan, brief],
    review: { artifact_refs: ["3"] },
  } as unknown as Detail;
  expect(split(detail)).toEqual({ asked: [code], other: [brief, plan] });
});
