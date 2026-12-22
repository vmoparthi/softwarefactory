import type { components } from "./schema";
import { visible } from "./text";

type Schemas = components["schemas"];
export type Info = Schemas["Info"];
export type Summary = Schemas["WorkItemSummary"];
export type Detail = Schemas["WorkItemDetail"];
export type Review = Schemas["ReviewRequest"];
export type Artifact = Schemas["StoredArtifact"]["content"];
export type StageRun = Schemas["StageRun"];
export type Stage = Schemas["Stage"];
export type Action = Schemas["HumanAction"];
export type Answer = Schemas["Answer"];

const KEY = "sf-key";

/** The link from the terminal ends in #key=... We keep the key for this tab only. */
export function takeKey(): void {
  const given = /^#key=(.+)$/.exec(location.hash)?.[1];
  if (given) {
    sessionStorage.setItem(KEY, given);
    history.replaceState(null, "", "/");
  }
}

export class Problem extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function call<T>(method: "GET" | "POST", path: string, body?: unknown): Promise<T> {
  let reply: Response;
  try {
    reply = await fetch(`/api${path}`, {
      method,
      headers: {
        Authorization: `Bearer ${sessionStorage.getItem(KEY) ?? ""}`,
        "Content-Type": "application/json",
      },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    });
  } catch {
    throw new Problem("The Console isn't running. Start it again with `sf console`.", 0);
  }
  if (!reply.ok) throw new Problem(await reason(reply), reply.status);
  if (reply.status === 204) return undefined as T;
  // Everything the page shows passes through here, so no text can hide something from the reader.
  return JSON.parse(await reply.text(), (_, value) =>
    typeof value === "string" ? visible(value) : value,
  ) as T;
}

async function reason(reply: Response): Promise<string> {
  try {
    const { detail } = (await reply.json()) as { detail: unknown };
    if (typeof detail === "string") return detail;
  } catch {
    // Not our format: say the number instead.
  }
  return `The Console answered with error ${reply.status}.`;
}

const item = (id: string) => `/work-items/${encodeURIComponent(id)}`;

export const api = {
  info: () => call<Info>("GET", "/info"),
  list: () => call<Summary[]>("GET", "/work-items"),
  get: (id: string) => call<Detail>("GET", item(id)),
  start: (request: string) => call<Summary>("POST", "/work-items", { request }),
  startAgain: (id: string) => call<Summary>("POST", `${item(id)}/start-again`),
  answer: (id: string, answer: Partial<Answer>) => call<void>("POST", `${item(id)}/answer`, answer),
};
