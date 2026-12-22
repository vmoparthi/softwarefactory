# Software Factory — Domain Model, State Machines and Artifact Schemas (v0.1 draft)

> Closes gap B5 in [05](05-design-review.md). Resource tree: [02 §4](02-platform-capabilities.md). Gates: [01 §4](01-architecture.md). Feedback: [04 §3.13](04-platform-core.md).
>
> Schemas below are written as compact YAML for readability; the implementation uses JSON Schema generated from **Pydantic models** in `sf_core` (ADR-0005).

## 1. Entities

| Entity | Key fields | Notes |
|---|---|---|
| **Org / Workspace / Project** | `id`, `name`, `policyRef`, `budgetRef`; Project: `repos[]`, `stackPack@ver`, `cloudPacks[]@ver`, `environments[]`, `mode: greenfield \| brownfield`, `onboardingStatus` | Pack versions are **pinned** per project |
| **IntakeEvent** | `id`, `source`, `type`, `subject`, `correlationKey`, `payloadRef` (untrusted), `receivedAt`, `state` (received, merged, triaged, parked, dropped, awaiting_confirmation, converted), `triage` (proposal), `workItemId?` | CloudEvents‑shaped; see [10](10-intake-and-triggers.md) |
| **TriggerRule** | `id@ver`, `source`, `when`, `correlationKey`, `workItem` template, `confirm` (`human` \| `none`), `limits` | Policy‑as‑code |
| **WorkItem** | `id`, `projectId`, `type` (new_project, feature, bug, hotfix, refactor, upgrade, migration, onboarding), `title`, `intent`, `requestedBy`, `priority`, `state`, `pipelineTemplate@ver`, `source` (person or trigger rule), `intakeEvents[]` | Created by a person or from Intake Events |
| **PipelineRun** | `id`, `workItemId`, `template@ver`, `state`, `currentStages[]`, `attempt` | One per Work Item attempt; keeps its template version |
| **StageRun** | `id`, `pipelineRunId`, `stage`, `state`, `attempt`, `rootCauseOf[]`, `inputs[]` (artifact refs), `outputs[]` | A new StageRun per rework or reroute attempt |
| **AgentRun** | `id`, `stageRunId`, `step`, `agent@ver`, `model`, `sessionRef`, `contextManifestRef`, `onBehalfOf`, `state`, `cost`, `traceId` | One isolated session each |
| **Artifact** | `id`, `type`, `schemaVersion`, `location` (git path + commit, or object key), `producedBy`, `status: current \| stale \| superseded`, `links[]` | Typed; validated against the schemas in §4 |
| **GateEvaluation** | `id`, `stageRunId`, `policy@ver`, **`mode`** (`human_approval` \| `human_on_exception` \| `automated`), `exceptionTriggersHit[]`, `state`, `checks[]`, `aiReview`, `approvals[]`, `decision`, `decidedBy` (`human` \| `policy`), `sampledForAudit` | One per gate attempt; see gate modes in 01 §4 |
| **Decision** | `id`, `workItemId`, `stageRunId`, `question`, `chosen`, `alternatives[]`, `undo: easy \| hard`, `decidedBy` (person or `agent@ver`), `status: active \| replaced` | Active decisions go into every later try and stage of the Work Item. An agent can only record `easy` ones, and can't replace a person's ([01 §4](01-architecture.md)) |
| **FeedbackRecord** | see §5 | Append‑only Ledger |
| **Approval / Waiver** | `who`, `role`, `decision`, `at`, `channel`, `selfApproved` ([12 §1](12-solo-migrations-secrets.md)); Waiver: `rule`, `justification`, `expiresAt` | |
| **Deployment** | `id`, `environment`, `version`, `state`, `lockId`, `rollbackOf?` | Created by the Deploy step in Ship |
| **SlotRequest** | `id`, `pools[]`, `orgId`, `projectId`, `repo`, `workItemId`, `priority` (hotfix, started, new), `state` (waiting, granted, running, released, expired), `callbackId`, `requestedAt`, `expiresAt` | One per agent run or build ([13 §2](13-scaling.md)) |
| **ChangeSet** | `id`, `workItemId`, `pullRequests[]` (repo, PR, merge order), `state`, `rollbackSet[]` | Groups linked PRs across repos ([08 §5.3](08-p1-gaps-design.md)) |
| **AgentDefinition** | `name@ver`, `stage`, `step`, `prompt ref`, `tools[]`, `modelRoute`, `outputSchema`, `evalStatus`, `approvalStatus` | Registry entry (04 §3.9) |
| **MemoryRecord** | `scope`, `type`, `content`, `source`, `status: active \| proposed \| retired` | 04 §3.6 |

**Traceability links** (`Artifact.links[]`): `story → design section → task → commit → test → deployment`, plus `feedback → memory → rule`. These links drive context assembly, stale marking on reroute, and audit evidence.

## 2. State machines

### 2.1 WorkItem
```mermaid
stateDiagram-v2
  [*] --> Draft
  Draft --> Ready: submitted, and confirmed if needed
  Draft --> Cancelled
  Ready --> InProgress: pipeline started
  InProgress --> Blocked: question for a person / escalation / budget exhausted / dependency
  Blocked --> InProgress: unblocked
  InProgress --> Delivered: live in the last environment, or merged if there is no Ship stage
  InProgress --> Rejected: gate rejected with stop
  InProgress --> Cancelled
  Delivered --> [*]
  Rejected --> [*]
  Cancelled --> [*]
```

### 2.2 StageRun (includes its gate)
```mermaid
stateDiagram-v2
  [*] --> Pending
  Pending --> Running: inputs ready, runner available
  Running --> Checking: agent finished, outputs valid against schema
  Running --> Failed: agent error / timeout
  Failed --> Running: retry (within limit)
  Failed --> Escalated: retries exhausted
  Checking --> AIReview: Layer 1 passed
  Checking --> Rework: Layer 1 failed (only affected steps re-run)
  AIReview --> AwaitingHuman: no blocking findings (mode human_approval, or an exception trigger hit)
  AIReview --> Passed: no blocking findings and no trigger (mode human_on_exception / automated)
  AIReview --> Rework: blocking findings
  AwaitingHuman --> Passed: approved
  AwaitingHuman --> Rework: request changes
  AwaitingHuman --> Rerouted: reroute to earlier stage
  AwaitingHuman --> Stopped: reject
  AwaitingHuman --> Escalated: SLA breached
  Rework --> Running: attempt < max_rework_loops
  Rework --> Escalated: attempt = max_rework_loops, or going in circles
  Running --> Escalated: hard-to-undo choice needs a person
  Escalated --> Running: person decides, saved as a Decision for the next try
  Escalated --> AwaitingHuman: person takes over, or a backup approver steps in
  Escalated --> Rerouted: person sends it to an earlier stage
  Escalated --> Stopped: person rejects
  Passed --> [*]
  Rerouted --> [*]
  Stopped --> [*]
```
Rules:
- **Escalated → Running** always carries a new `Decision`. If the loop had stopped, the attempt count resets, once per StageRun. Answering a question about a choice doesn't change the count. Security and test checks still apply; a Decision can't waive them.
- **Ship** is approved before the last environment. After `Passed`, the Deployment (§2.4) runs and is verified, and rolls back by itself if verification fails.
- **Build** can only pass when every step is green on the head commit of the pull request.
- **Rerouted** ends this StageRun; the PipelineRun starts a new StageRun at the target stage, and every artifact downstream of the target is marked `stale`.
- If any downstream Deployment exists, a reroute instead creates a **fix‑forward Work Item** or rollback (never silent changes to deployed state).
- **Paused** is a cross‑cutting flag (budget exhausted, model outage, policy change) that freezes a run without changing its state.

### 2.3 AgentRun
`Queued → Starting → Running → (Succeeded | Failed | TimedOut | BudgetExceeded | Cancelled)`. A stall detector marks runs with no progress for N minutes, or repeated identical tool calls, as `Failed(stalled)`.

### 2.4 Deployment
`Planned → Locked (env lock acquired) → Deploying → Verifying → (Live | RolledBack | Failed)`. Only one Deployment per environment holds the lock; others queue.

## 3. Definition of Done per stage

Every stage declares required outputs. A StageRun cannot leave `Running` unless its outputs validate (schema), and the gate's Layer 1 checks those outputs first.

| Stage | Step | Required artifacts (P1 in bold) |
|---|---|---|
| **Define** | Clarify | **`intake.brief`** |
| | Requirements | **`requirements.prd`** |
| **Design** | Architecture | **`design.architecture`**, **`design.adr[]`**, `design.api_contract[]`, `design.deployment_spec` |
| | Plan | **`plan.tasks`** |
| **Build** | Code | **`code.change`** (branch + PR) |
| | Test | `test.report`, `test.traceability` (P1: test results in the PR checks) |
| | Security | `security.report`, `security.threat_model_delta` (P1: secret and dependency scans in the PR checks) |
| | Review | **`review.verdict`** (stored as `aiReview` on the GateEvaluation) |
| **Ship** | Package | `build.artifact`, `build.sbom`, `build.provenance` |
| | Infrastructure | `infra.plan`, `infra.cost_delta` |
| | Deploy | `deploy.record` |
| Onboarding | | `onboarding.profile`, `onboarding.baseline`, `onboarding.architecture_summary`, `onboarding.pack_overlay` |

## 4. Artifact schemas (P1 stages)

### 4.1 `intake.brief`
```yaml
type: intake.brief
schemaVersion: 1
problem: string                 # in the requester's words, clarified
goals: [string]
non_goals: [string]
users: [string]
constraints: { budget?, deadline?, compliance?: [string], target_clouds?: [string], stack_preference? }
project_type: enum[web_app, api, worker, library, cli, data_pipeline, other]
open_questions: [{ question, answer?, answered_by? }]   # must all be answered to pass
```

### 4.2 `requirements.prd`
```yaml
type: requirements.prd
schemaVersion: 1
summary: string
stories:
  - id: S-1                      # stable id, used in trace links
    as_a: string
    i_want: string
    so_that: string
    priority: enum[must, should, could]
    acceptance_criteria:          # each must be testable
      - id: S-1.AC-1
        given: string
        when: string
        then: string
non_functional:
  - { category: enum[performance, availability, security, privacy, accessibility, cost, other], requirement: string, measure: string }
out_of_scope: [string]
assumptions: [string]
```
Layer 1 checks: every story has ≥1 acceptance criterion; ids unique; every NFR has a measure; no open questions left from intake.

### 4.3 `design.architecture` and `design.adr`
```yaml
type: design.architecture
schemaVersion: 1
context: string                  # system context; brownfield: link to onboarding summary
components:
  - { id, name, responsibility, technology, owns_data?: [string] }
interactions:
  - { from, to, protocol, sync: bool, description }
data_model:
  - { entity, fields: [{ name, type, pii: bool }], store }
deployment_spec:                 # cloud-neutral; mapped by the Cloud Pack
  services: [{ name, kind: enum[http, worker, scheduled, function], scaling: { min, max }, slo?: { availability, latency_p95_ms } }]
  datastores: [{ name, kind: enum[relational, document, cache, object, queue, stream] }]
story_coverage: [{ story: S-1, components: [id] }]    # every "must" story covered
risks: [{ risk, mitigation }]
cost_estimate: { monthly_usd: number, assumptions: string }
```
```yaml
type: design.adr
schemaVersion: 1
id: ADR-n
title: string
status: enum[proposed, accepted, superseded]
context: string
decision: string
alternatives: [{ option, reason_rejected }]
consequences: [string]
```
Layer 1 checks: every *must* story covered; no PII field without a store that supports encryption; deployment spec valid; cost within project budget.

### 4.4 `plan.tasks`
```yaml
type: plan.tasks
schemaVersion: 1
tasks:
  - id: t-1
    title: string
    repo: string
    stories: [S-1]               # at least one
    depends_on: [task_id]
    touches: [path_glob]         # lets independent tasks run in parallel (P2)
```
Layer 1 checks: every *must* story has a task; every task links to a story; no cycles.

### 4.5 `code.change`
```yaml
type: code.change
schemaVersion: 1
repo: string
branch: string
pull_request: url
base_commit: sha
head_commit: sha
tasks: [task_id]                 # from plan.tasks
stories: [S-1]
files_changed: [{ path, change: enum[add, modify, delete] }]
new_dependencies: [{ name, version, licence }]
tests_added: [path]
migration: bool                  # true → data.migration artifact, 12 §2
summary: string                  # for the review packet
```
Layer 1 checks: build passes; lint/format; tests pass (brownfield: no worse than baseline); secret scan clean; every new dependency passes licence and reputation checks.

## 5. FeedbackRecord (Ledger)
```yaml
type: feedback.record
schemaVersion: 1
id: uuid
gate_evaluation_id: uuid
stage_run_id: uuid
work_item_id: uuid
decision: enum[approve, request_changes, reject, reroute, take_over, decide]   # decide = answers an escalation
comments:
  - { anchor: { artifact_id, path?, line?, section? }, text, category: enum[requirements, architecture, correctness, security, style, cost, test_gap, other], severity: enum[blocking, non_blocking] }
reroute: { target_stage, target_step?, reason, root_cause_step }     # when decision = reroute
decision_ref: uuid               # the Decision record, when decision = decide
human_edit: { commit_sha? , diff_ref? }                  # when decision = take_over
context: { agent: name@ver, model, context_manifest_ref, ai_review_verdict, ai_review_score }
reviewer: { user_id, role }
created_at: timestamp
```

Records are never edited. What is learned from feedback later is a **separate record** in the same ledger ([ADR-0009](../adr/0009-dynamodb-records-and-ledger.md)):
```yaml
type: feedback.link
schemaVersion: 1
id: uuid
feedback_id: uuid
derived: { kind: enum[memory, eval_case, rule_proposal], id: uuid }
created_at: timestamp
```

## 6. Storage
Entities live in DynamoDB: `sf-core` (records), `sf-ledger` (FeedbackRecord) and `sf-locks` (deploy and intake locks, slot requests). Keys, main lookups and consistency rules: [ADR-0009](../adr/0009-dynamodb-records-and-ledger.md).

## 7. Versioning rules
- Every artifact carries `schemaVersion`; schema changes are additive within a major version.
- Pipeline templates, agent definitions, packs and policies are versioned; a running PipelineRun keeps the versions it started with (executions start on a published Lambda version/alias).
- Upgrading a project's pinned pack version is itself a Work Item (type `upgrade`) and goes through gates.
