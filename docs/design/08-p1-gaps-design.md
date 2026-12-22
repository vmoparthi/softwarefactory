# Software Factory — P1 Gap Designs (v0.1 draft)

> Designs for the gaps marked **P1** in [05-design-review.md](05-design-review.md): B6–B10. They are needed during the P1 walking skeleton, and fully in place by P2 ([roadmap](roadmap.md)).
> Builds on: [01 architecture](01-architecture.md) · [04 Platform Core](04-platform-core.md) · [07 domain model](07-domain-model.md) · [ADR-0007 orchestration](../adr/0007-orchestration-lambda-durable-functions.md)

| # | Gap | Section | Needed in |
|---|---|---|---|
| B6 | Concurrency and conflicts | §1 | P1 basic (branches, merge queue, deploy lock), P2 full (parallel coders) |
| B7 | Reroute after deploy | §2 (resolved in 07) | P2 (first deploys) |
| B8 | Review fatigue | §3 | P1 (review packet), P2–P3 (batching, earned autonomy) |
| B9 | Failure handling | §4 | P1 |
| B10 | Monorepos and multi‑repo systems | §5 | P1 monorepo basics, P2 multi‑repo |

---

## 1. Concurrency and conflicts (B6)

Conflicts happen at three levels.

### 1.1 Inside one Work Item
**Default: one coder agent.** It works through the task plan in order, on the Work Item branch, so nothing can conflict. Long work continues in a new session from the last commit (§4).

**Parallel coders are for large work only (P2)** ([ADR-0010](../adr/0010-four-stages-and-simpler-platform.md)). They're used when the plan has several independent tasks, and the design approval shows the split:
- **Ownership comes from the task plan.** Each task in `plan.tasks` declares a `touches` set (paths, modules or components it will write). Tasks whose write sets overlap get a dependency edge and run one after another. Only tasks with disjoint write sets run in parallel.
- **Hotspot files** that many tasks need (dependency manifests, lockfiles, route registries, DB migrations, generated code) are never edited in parallel. Tasks *request* changes to them, and a final **integration task** applies all requests in one place.
- **Branches** (task branches exist only for parallel work):
  ```
  main
   └─ wi/<work-item-id>                 ← Work Item branch; the PR to main comes from here
       ├─ wi/<id>/t-1   (coder task 1)
       ├─ wi/<id>/t-2   (coder task 2)
       └─ wi/<id>/integration
  ```
- **Merge agent:** merges task branches into the Work Item branch in dependency order and re‑runs Layer 1 checks after each merge.
  - Trivial conflicts (formatting, imports, adjacent lines) → resolved by the merge agent and recorded.
  - Semantic conflicts → a rework task goes back to the owning coder, with both diffs.
  - Still conflicting after N attempts → escalate to a human.

### 1.2 Across Work Items on the same repo
- Every Work Item PR goes through a **merge queue** (GitHub merge queue, or ours for other SCMs). Checks run against the *latest* main before merge.
- **Stale base:** if main moved, the factory rebases automatically and re‑runs Layer 1. A rebase that changes behaviour (non‑trivial conflicts) re‑opens the Build gate.
- **No component locks.** The merge queue finds real conflicts, and the second Work Item is rebased and re‑checked.
- **Concurrency limits:** max active Work Items per project and per repo, max agent runs per tenant. The work queue stops one project starving others ([13 §2](13-scaling.md)).

### 1.3 Deployments
- **One deploy lock per environment.** It is held by the Deployment record (07 §2.4) and implemented as a lease in the `sf-locks` DynamoDB table (conditional write with expiry), taken and released in durable‑function steps. Other deployments queue in order.
- **Freeze windows** per environment (e.g. no prod deploys on Friday evenings), set in policy.
- **Promotion order** dev → staging → prod is enforced; a version can't skip an environment unless policy allows it.

---

## 2. Reroute after deploy (B7)
Resolved in [07 §2.2](07-domain-model.md) and [04 §3.13](04-platform-core.md): a reroute past a stage whose output is already deployed **never silently changes deployed state**. It creates a **fix‑forward Work Item** (default) or triggers a **rollback** (if the reviewer chooses it, or verification fails). The original Work Item links to the new one.

---

## 3. Review fatigue (B8)

The human review requirement at every gate stays (as specified). The goal is to make each review **fast, focused and rare enough to stay careful**.

### 3.1 Measure it
| Metric | Warning sign |
|---|---|
| Human wait time per gate | Rising week over week |
| Reviews per person per day | Above team threshold (default 15) |
| Time spent per review vs size of change | **Rubber‑stamping**: big changes approved in seconds |
| Questions asked per Work Item | Rising: agents stop too often. Near zero with many reversed choices: they stop too rarely |
| Override rate | Near zero for a long time (no real checking) or very high (agents not good enough) |

The Console shows these per reviewer and team. Rubber‑stamping triggers a gentle nudge and a sample audit, not a block.

### 3.2 Better review packets
Every packet opens with a **one‑screen summary**:
1. What changed and why, in 5 lines, linked to stories.
2. **Choices the agent made**, each with the alternative, so they're easy to reverse ([01 §4](01-architecture.md)).
3. **Risk score** and why (size, blast radius, environment, sensitive areas touched).
4. What the AI reviewer flagged, and what it checked and found fine.
5. **"Look here first"**: the 3–5 places most worth a human's attention.
6. Diff ordered by risk, not by file name; generated and mechanical changes collapsed.

### 3.3 Fewer, better‑timed reviews
- **Pipeline profiles per Work Item type:** small types (chore, dependency bump, docs) use a shorter pipeline with fewer gates. The human gate is still there, just at fewer points.
- **Combined gates:** for small Work Items, Define and Design can be approved together in one packet.
- **Batch approvals:** similar low‑risk items (e.g. 10 dependency bumps) are reviewed together in one screen, while each still gets its own decision record.
- **Smart routing:** by CODEOWNERS and role, with load balancing, delegation and out‑of‑office handling.
- **SLAs and escalation** (already in gate policy): reminders, then escalation to a backup approver.

### 3.4 Looser gate modes (optional, off by default)
Earned autonomy is now expressed through **gate modes** (`human_approval`, `human_on_exception`, `automated`), defined with their guardrails in [01 §4](01-architecture.md). Review fatigue is the main reason to move a gate to `human_on_exception`, and only with eval evidence and org approval. Autonomy is **revoked automatically** after an incident, an override, or an agent or model version change.

---

## 4. Failure handling (B9)

### 4.1 Principles
1. **Every failure has a state, an owner and a notification.** Nothing fails silently (states in 07 §2).
2. **Idempotent steps.** Every durable‑function step carries an idempotency key; tools that are not idempotent (deploy, IaC apply, PR creation) check current state before acting.
3. **Checkpoints in git.** Coder agents commit work‑in‑progress to their branch at regular steps, so a crashed session resumes from the last commit, not from zero.
4. **Pause, don't burn.** When the cause is outside the agent (outage, budget, quota), pause the run and notify rather than retrying forever.

### 4.2 Failure catalogue

| Failure | Detection | Automatic response | Then |
|---|---|---|---|
| Model throttling (429) | Model Gateway | Retry with backoff and jitter; switch to fallback route if allowed | If sustained: start fewer new runs on that route ([13 §2.4](13-scaling.md)), alert admins (likely quota; see 03 pre‑flight) |
| Model provider outage | Gateway error rate | Pause affected AgentRuns (`Paused` flag) | Resume automatically when healthy |
| Budget exhausted | Gateway / Runtime launcher | Hard stop; StageRun `Paused` | Notify the budget owner; a budget increase is an approval |
| Agent stuck or looping | Stall detector: no progress for N min, repeated identical tool calls, token burn without output | Kill session; retry once with a "you appear stuck" hint and the last checkpoint | Then `Failed(stalled)` → escalate |
| Rework going in circles | Same finding returns, fixes undo each other, or the change outgrows the plan | Stop before the attempt limit | A person decides; the answer becomes a rule for the next try ([01 §4](01-architecture.md)) |
| Invalid output (schema) | Output validation | One repair attempt with the validation errors | Then `Failed` → retry or escalate |
| Tool failure | Tool Gateway | Retry idempotent tools; for non‑idempotent, reconcile state first | Escalate with the tool log |
| Sandbox / session crash | Runtime | Restart session from the last git checkpoint | Count towards retry limit |
| Partial IaC apply | Infra tool exit state | Stop; refresh state; produce a new plan showing the actual vs intended difference | Human review of the new plan (never auto‑apply after partial failure) |
| Deploy verification fails | Health checks, smoke tests, SLO canary | **Automatic rollback** | Fix‑forward Work Item created |
| SCM or tracker outage | Integration health | Queue writes; pause runs that need them | Resume and replay queued writes |
| GitHub rate limit reached | Rate-limit headers, 403 or 429 | Obey `retry-after`; approvals and merges first; other writes wait in line | Catch up when the limit resets ([13 §3](13-scaling.md)) |
| Control plane restart | — | Durable executions resume from checkpoints | No action |
| DynamoDB throttling or outage | Throttling or service errors | Retries with backoff; durable step retries | No action if within RTO |

### 4.3 Runbooks
Each row above has a runbook (P1: in docs; P3: linked from the Console's Health page and included in support bundles).

---

## 5. Monorepos and multi‑repo systems (B10)

### 5.1 Model
- A **Project** has `repos[]`, each with a role: `service`, `library`, `infra`, `docs`, `config`.
- A **component map** (from onboarding, 01 §3a) lists components, which repo and path each lives in, and the dependencies between them (package dependencies, API calls, shared schemas).

### 5.2 Monorepos
- Components are paths or packages inside one repo; CODEOWNERS per path drives review routing.
- **Affected‑graph builds:** use the repo's own tool (Nx, Turborepo, Bazel, Gradle) through the Stack Pack to build and test only what a change affects. Fall back to a full build when unknown.
- Many Work Items can run in one monorepo. The merge queue (§1.2) handles the ones that touch the same files.

### 5.3 Changes across repos
- Tasks in the plan carry a `repo`. The plan orders tasks by the dependency graph: **providers before consumers** (e.g. library → publish → services that use it).
- A **change set** groups the linked PRs of one Work Item:
  - All PRs must pass their gates and be green before **any** of them merges.
  - Merge order follows the dependency graph; versions are published in between when needed.
  - If one merge or deploy fails, the change set has a defined **rollback set**.
- **Contract changes** (API, event or schema) are detected from `design.api_contract` diffs and flagged in the review packet. Consumer contract tests run against provider changes before merge.
- **Context across repos:** each repo has its own index, plus a cross‑repo symbol and API graph so agents can see who calls what.

---

## 6. What changes in other docs
- 07 domain model: `plan.tasks` gains `touches[]` and `repo`; new entity **ChangeSet**; `Paused` flag already present.
- Gate policy (01 §4): new keys `profiles` (per Work Item type), `batch_approval`, `earned_autonomy` (off by default), `freeze_windows`.
- 04 Orchestration: deploy lock and merge‑queue workflows; stall detector in the Runtime launcher.
