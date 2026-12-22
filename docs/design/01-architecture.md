# Software Factory — Architecture Design (v0.1 draft)

> See also: [02-platform-capabilities.md](02-platform-capabilities.md) (platform capability map) · [03-aws-deployment-and-distribution.md](03-aws-deployment-and-distribution.md) (AWS hosting, Marketplace, open source) · [04-platform-core.md](04-platform-core.md) (Platform Core pillars, AgentCore and open source flavors) · [ADR-0001](../adr/0001-aws-hosting-marketplace-open-core.md) · [ADR-0002](../adr/0002-agentcore-first-provider-flavors.md) · [ADR-0003](../adr/0003-single-postgres-database.md) · [05 review](05-design-review.md) · [06 threat model](06-security-threat-model.md) · [07 domain model](07-domain-model.md) · [08 P1 gap designs](08-p1-gaps-design.md) · [09 Stack Packs](09-stack-packs.md) · [10 Intake and triggers](10-intake-and-triggers.md) · [11 Code to build](11-code-to-build.md) · [12 Solo users, database changes, app secrets](12-solo-migrations-secrets.md) · [13 Scaling](13-scaling.md) · [ADR-0004](../adr/0004-orchestration-temporal-on-kubernetes.md) · [ADR-0005](../adr/0005-python-core-language.md) · [ADR-0006](../adr/0006-community-first-fully-open-source.md) · [ADR-0010](../adr/0010-four-stages-and-simpler-platform.md) · [roadmap](roadmap.md)

## 1. Vision

A platform that takes an idea for **any kind of project** (web app, API, mobile backend, data pipeline, CLI, ML service…) and delivers it to **any cloud** (AWS, GCP, Azure, Kubernetes, on‑prem). **AI agents** do the work at every stage of the lifecycle. Every stage ends at a **gate** that needs **both** an automated review and a human review before work moves on.

### Goals
- **Project‑agnostic:** stacks plug in as *Stack Packs*; the core knows nothing about any one language or framework.
- **Cloud‑agnostic:** targets plug in as *Cloud Packs* on top of a common infrastructure‑as‑code layer.
- **Agent at every step:** each stage has a dedicated agent with its own instructions, tools and permissions.
- **Dual‑gated:** automated checks plus an AI reviewer, then human approval, at every gate, set by policy.
- **Traceable:** every output is versioned in git; every decision (by an agent or a person) goes in an audit log.
- **Resumable:** long runs survive crashes, restarts and days‑long human waits.

### Non‑goals (v1)
- Replacing human accountability for production changes.
- Building our own LLM, IaC engine or CI system: we orchestrate existing ones.

---

## 2. Core concepts

| Concept | Meaning |
|---|---|
| **Project** | A product being built. Has a repo, a Stack Pack, one or more Cloud targets, and a Gate Policy. |
| **Work Item** | A unit of intent: "new project", "add feature X", "fix bug Y". Starts one Pipeline Run. |
| **Pipeline** | An ordered set of Stages (a DAG; some stages can run in parallel). Defined in YAML per project type. |
| **Stage** | One lifecycle step (e.g. *Design*). Has an Agent, inputs, required outputs and a Gate. |
| **Agent** | An LLM worker with a role prompt, a tool allow‑list, a sandboxed workspace and a budget. |
| **Artifact** | A stage output: spec, ADR, code diff, test report, IaC plan, deployment record. Stored in git or the artifact store. |
| **Gate** | A checkpoint: automated checks, then AI review, then human review. Result: pass, rework, or reject. |
| **Stack Pack** | Plugin for a tech stack: templates, build/test/lint commands, conventions, reviewer rubrics. |
| **Cloud Pack** | Plugin for a target: IaC modules, deploy strategy, credential method, cost estimator. |

---

## 3. Lifecycle stages

```mermaid
flowchart LR
  A[1 Define] --> B[2 Design]
  B --> C[3 Build]
  C --> D[4 Ship]
  D --> E([Running app])
  E -.alerts and new requests.-> A
```

Each stage has one gate. Why four stages and not twelve: [ADR-0010](../adr/0010-four-stages-and-simpler-platform.md).

| # | Stage | Key outputs | A person approves |
|---|---|---|---|
| 1 | **Define** | Clarified problem, requirements, user stories, acceptance criteria | What we'll build, and how we'll know it's done |
| 2 | **Design** | Architecture, ADRs, API contracts, chosen Stack and Cloud Pack, cost estimate, task plan | How we'll build it |
| 3 | **Build** | One pull request with code, tests, scan results and review | The pull request |
| 4 | **Ship** | Signed package, infrastructure plan, deployment record | The production release |

### Steps inside each stage
Steps keep their own agent, tools, model and checks. A step has no human gate of its own.

| Stage | Step | Agent | Automated checks (examples) |
|---|---|---|---|
| Define | Clarify | Product Agent | Required fields present; questions answered |
| Define | Requirements | Product Agent | Every story has testable criteria |
| Design | Architecture | Architect Agent | Contracts are valid OpenAPI/AsyncAPI; ADRs complete; cost within budget |
| Design | Plan | Architect Agent | Every task traces to a story; no cycles |
| Build | Code | Coder Agent (one by default, [08 §1.1](08-p1-gaps-design.md)) | Compiles; lint and format; no secrets |
| Build | Test | Test Agent | Tests pass; coverage ≥ threshold; acceptance criteria mapped to tests |
| Build | Security | Security Agent | SAST, dependency, secret, infrastructure code and licence scans |
| Build | Review | Reviewer Agent (independent of the coder) | Rubric score ≥ threshold; no unresolved blocking comments |
| Ship | Package | Release Agent, only when something fails | Reproducible build; image scan; signed |
| Ship | Infrastructure | Infra Agent | Plan succeeds; infrastructure rules; drift check; cost change |
| Ship | Deploy | Release Agent | Health checks, smoke tests, canary analysis, automatic rollback |

**Ship's approval comes before the last environment** (normally production). Packaging and staging happen first, so the person approves something that already runs. Two cases stop earlier for a person: a **risky infrastructure plan** (deletes or replaces resources, widens access, or exceeds the cost limit) and a **destructive data change** ([12 §2](12-solo-migrations-secrets.md)).

**Operate is not a stage.** It runs all the time: alerts, new vulnerabilities and user feedback go to [intake](10-intake-and-triggers.md) and become new Work Items.

**Pictures of each stage:** [Define](../diagrams/stage-define.svg) · [Design](../diagrams/stage-design.svg) · [Build](../diagrams/stage-build.svg) · [Ship](../diagrams/stage-ship.svg) · [all diagrams](../diagrams/README.md)

### Shorter paths
Pipelines are **templates**:

| Work | Path | Approvals |
|---|---|---|
| New project or feature | Define → Design → Build → Ship | 4 |
| Small feature | Define and Design approved together → Build → Ship | 3 |
| Hotfix or small bug | Build → Ship | 2 |
| Library | Define → Design → Build → Ship (publishes the package, no infrastructure or deploy) | 4 |

Every path includes Build with **all** its checks. Existing codebases first go through the **Onboarding pipeline** (§3a).

---

## 3a. Onboarding existing codebases (gap B2)

Most customers start from code they already have. Before any Work Item runs against an existing repo, the project goes through an **Onboarding pipeline**. It is gated like every other pipeline, and starts **read‑only**: no writes to the repo or cloud until onboarding is approved.

```mermaid
flowchart LR
  O1[1 Connect] --> O2[2 Discover]
  O2 --> O3[3 Baseline]
  O3 --> O4[4 Understand]
  O4 --> O5[5 Configure]
  O5 --> O6[6 Confirm]
```

| # | Step | Agent | Outputs | Automated checks |
|---|---|---|---|---|
| 1 | **Connect** | — | Repo(s) linked with read‑only access; linked repos for multi‑repo systems | Access works; size and language summary |
| 2 | **Discover** | Discovery Agent | Detected languages, frameworks, build tools, test frameworks, existing CI/CD, IaC, environments, deploy targets | Detection confidence per item |
| 3 | **Baseline** | Build/Test Agent | **Baseline health report:** does it build, which tests pass/fail/flake, coverage, lint and security findings today | Build and test run inside a sandbox; results recorded as the baseline, *not* as failures |
| 4 | **Understand** | Architect Agent | As‑is architecture summary, module map, dependency graph, **extracted conventions**, risky areas (low coverage, high churn), code index | Every claim links to files; index built |
| 5 | **Configure** | Platform Agent | Matching **Stack Pack**, or the **generic fallback pack** with discovered commands ([09 §6](09-stack-packs.md)), plus a project‑specific pack overlay, pipeline template, gate policy, how to integrate existing CI/CD and deploys | Pack conformance checks pass on this repo |
| 6 | **Confirm** | — | Human review of everything above; corrections go into project memory | Human approval by a maintainer + architect |

**After onboarding, Work Items run in *brownfield mode*:**
- **Do no harm:** baseline failures are known; a gate fails only if a change makes things *worse* than the baseline (new failures, lower coverage, new findings).
- **Follow the existing conventions** (from step 4) over Stack Pack defaults; differences are recorded in the pack overlay.
- **Integrate, don't replace:** by default the factory triggers and reads the customer's existing CI and deploy tooling (e.g. GitHub Actions, Argo CD) instead of introducing its own.
- **Smaller changes:** the task plan keeps diffs small and isolated in risky areas; risky areas need stricter review.
- **Keep it fresh:** the code index and the architecture summary refresh on each merge; a scheduled re‑baseline catches drift.

---

## 4. Gate design (the heart of the system)

![The loop every stage runs: an agent works, automatic checks and a separate AI reviewer check the result, then a person approves. Failed work is tried again up to 3 times. If tries run out, the work goes in circles, or a choice is hard to undo, a person decides, and the answer becomes a rule for the next try](../diagrams/gate-loop.svg)

Editable source: [gate-loop.drawio](../diagrams/gate-loop.drawio). It shows the default mode, where a person reviews every item. The person reviewing can also send the work back to an earlier stage, take it over or reject it.

### Layer 1: Deterministic checks
Tool‑based and objective: tests, linters, scanners, schema validators, `terraform plan`, infrastructure rules, cost estimators. Fast and cheap, so they always run first.

### Layer 2: AI review
- A **separate reviewer agent**: different role prompt, no access to the producer's reasoning, and optionally a different model. This avoids rubber‑stamping its own work.
- Scores the output against a **stage rubric**, supplied by the Stack Pack and the stage definition. Example for Design: meets the requirements, scales, secures data, fits the cost budget, operable.
- Output is structured: `verdict`, `score`, `findings[] {severity, location, rationale, suggested_fix}`.
- Blocking findings send the work back automatically; non‑blocking findings are passed on to the human reviewer.

### Layer 3: Human review
- The reviewer sees a **review packet**: artifact diff, Layer 1 results, AI review findings, a risk summary, and links to traces.
- Actions: **Approve**, **Request changes** (comments go back to the agent as instructions), **Reject**, **Take over** (a human edits directly).
- Delivered where people already work: the factory console, GitHub/GitLab PR reviews, and Slack/Teams approval buttons.
- **Role‑based:** e.g. Design needs an Architect, a risky infrastructure plan needs a Platform engineer, a production release needs a Release owner. Two‑person rule available for production.

### Gate modes
Every gate runs in one of three modes, set by policy:

| Mode | Who decides each item | Flow |
|---|---|---|
| **`human_approval`** (default) | A person, for **every** item | Layer 1 checks → AI review → person approves, requests changes, reroutes or rejects |
| **`human_on_exception`** | A person only for **risky** items | Layer 1 → AI review → policy checks the **exception triggers**. Any trigger sends the item to a person, with the reason shown; otherwise it passes and approvers are notified |
| **`automated`** | Checks and policy rules | Layer 1 → AI review → policy decides pass or fail. No person per item; every decision recorded; a sample can be reviewed afterwards |

**Guardrails on modes**
1. **Default is `human_approval` everywhere.** The other modes are opt‑in.
2. **The org decides which modes each gate may use.** Some gates are fixed at `human_approval` and lower levels cannot loosen them: production releases, destructive data migrations, risky infrastructure plans, changes to policies/rubrics/agent definitions, procedural memory rules, and waivers.
3. **Loosening a gate needs evidence and approval:** eval data showing AI reviewer and human agreement for that stage (04 §3.10), plus an org admin's approval. The change itself is audited.
4. **Automatic step back** to a stricter mode after an incident, a human override, a rollback, or a change of agent or model version.
5. **Mode is recorded on every decision**, so audits show which items no person saw.
6. Items using the **generic fallback pack** count as one risk level higher ([09 §6](09-stack-packs.md)).

### Gate policy (policy‑as‑code, per project)
This is the full design. The Gate Engine so far supports what is in [`policies/gates/default.yaml`](../../policies/gates/default.yaml). It refuses settings it doesn't act on yet (`sla_hours`, `sample_for_audit`, `change_grows_beyond_plan`, `policy_warnings`), so a policy never promises something that doesn't happen.

```yaml
org_guardrails:
  fixed_human_approval: [ship.release, infra.risky, data.migration.destructive, policy.change, agent.change, memory.procedural, waiver]
  allowed_modes: { default: [human_approval, human_on_exception], docs_update: [human_approval, human_on_exception, automated] }

gates:
  default:
    mode: human_approval
    automated: required
    ai_review: { required: true, min_score: 0.8 }
    human:     { approvers: 1, roles: [maintainer] }
    max_rework_loops: 3
    going_in_circles:        # stop early and ask a person
      same_finding_returns: 2
      change_grows_beyond_plan: 2x
    ask_first: [stored_data, public_contract, security, new_dependency, infrastructure, cost, test_setup]
    sla_hours: 24            # remind, then escalate
  design:
    human: { approvers: 1, roles: [architect] }
  ship.release:
    human: { approvers: 2, roles: [release-owner], separation_of_duties: true }
  infra.risky:               # an extra stop inside Ship, only when the plan is risky
    human: { approvers: 1, roles: [platform-engineer] }
  build:
    mode: human_on_exception          # opt-in example; requires evidence + admin approval
    exception_triggers:               # any one sends the item to a person
      - risk_score_gte: medium
      - ai_review: { verdict_not: pass, score_lt: 0.9 }
      - touches: [auth/**, payments/**, migrations/**, infra/**]
      - new_dependencies: true
      - policy_warnings: true
      - first_run_of_agent_version: true
      - generic_pack: true
    sample_for_audit: 5%              # random after-the-fact human review
  docs_update:
    mode: automated
    sample_for_audit: 10%
```

### Gates on a pull request
The Build stage works on **one pull request**. Its steps (code, test, security, review) report as separate checks, and a person gives **one GitHub approval** once they're green. Policy adds approvers for risky changes. Details: [11 §6](11-code-to-build.md).

### Rework loop
Findings are turned into a structured task for the agent of the step they concern. Only affected steps re-run, for quick feedback. The full set of checks must then be green on the exact commit that merges.

**When the loop stops and a person decides:**
- `max_rework_loops` attempts have failed, or
- the work is **going in circles**: the same blocking finding comes back after a fix, fixes undo each other, or the change grows far beyond the task plan.

**The person's answer becomes a rule.** It's saved as a **decision** on the Work Item. The next try gets it as a fixed instruction, and the AI reviewer checks that it was followed. The attempt count starts again, but only once. If the loop stops again, the person takes over, reroutes or rejects.

### Choices the agent may settle itself
Stopping for every open question wastes people's time, so the test is **how hard the choice is to undo**:

| Choice | Examples | What happens |
|---|---|---|
| **Easy to undo** with an ordinary code change | Internal structure, naming, a private helper | The agent picks one, and lists the choice and the alternative at the top of the review packet |
| **Hard to undo** | Stored data, public APIs or events, security behaviour, new dependencies, infrastructure, cost above the limit | The agent stops and asks a person |

- A choice already approved in Define or Design isn't asked again.
- If it's unclear which kind a choice is, it counts as hard to undo.
- **Changing how tests run** (`conftest.py`, test configuration) also stops for a person, because it could hide failing tests.
- **An answer only counts if the work follows it.** After a "no", or if the agent does something else, the person is asked again.
- The agent's own label isn't trusted. The Gate Engine also checks the paths and contracts that changed, and stops the work if a hard-to-undo choice was labelled easy.
- This never skips a gate. The person still approves the stage and can reverse any listed choice.

---

## 5. System architecture

> This is the logical view. Concrete providers per pillar (AgentCore, `local`) are in [04-platform-core.md §2](04-platform-core.md); the AWS deployment is in [03](03-aws-deployment-and-distribution.md).

```mermaid
flowchart TB
  subgraph UI[Interfaces]
    Console[Factory Console - web]
    CLI[sf CLI]
    Chat[Slack / Teams]
    SCM[GitHub / GitLab PRs]
  end

  subgraph Core[Factory Core]
    API[Factory API]
    Orch[Orchestrator - durable workflows]
    GateEng[Gate Engine + Policy]
    Reg[Pack Registry - Stack & Cloud Packs]
    Audit[Audit Log - append-only]
  end

  subgraph Exec[Execution Plane]
    Runner[Agent Runner]
    Sandbox[Sandboxed workspaces - containers / microVMs]
    Tools[Tool layer - MCP servers: git, build, test, scanners, IaC, cloud CLIs]
  end

  subgraph Data[State]
    PG[(DynamoDB - records, Feedback Ledger)]
    Git[(Project git repos - source of truth)]
    Obj[(Object store - logs, reports, packets)]
    Vault[(Secrets - Vault / cloud KMS)]
  end

  subgraph Clouds[Targets]
    AWS & GCP & Azure & K8s[Kubernetes / on-prem]
  end

  UI --> API --> Orch
  Orch --> GateEng
  Orch --> Runner --> Sandbox --> Tools
  Orch --> Reg
  Tools --> Git
  Tools -->|short-lived OIDC creds| Clouds
  Core --> PG
  Exec --> Obj
  Runner --> Vault
  Orch --> Audit
```

### On AWS: services by layer (Community edition, `agentcore` flavor)

| Layer | AWS services |
|---|---|
| **API and Console** | **API Gateway + Lambda** (FastAPI); Console as static files on **S3 + CloudFront** ([ADR-0008](../adr/0008-control-plane-lambda-api-gateway.md)) |
| **Intake** | GitHub Issues (label `factory`, `/factory`) → **API Gateway + Lambda** (verify webhook) → **EventBridge** ([10](10-intake-and-triggers.md)) |
| **Orchestrator** | **Lambda durable functions**: one durable execution per Work Item; callbacks for approvals ([ADR-0007](../adr/0007-orchestration-lambda-durable-functions.md)) |
| **Each stage** | **Context Engine** (Lambda: linked documents, repo map, Memory) → **AgentCore Runtime** running the stage's agent, with any **Bedrock** model → tools through **AgentCore Gateway + Policy (Cedar) + Identity** |
| **Gate** | **CodeBuild** checks → AI reviewer (separate agent, can use another model) → person approves in the **GitHub PR**; the review webhook resumes the durable execution ([11](11-code-to-build.md)) |
| **Memory, records, observability** | **AgentCore Memory** (task episodes, facts, approved rules, feedback); **DynamoDB** (records, Feedback Ledger, [ADR-0009](../adr/0009-dynamodb-records-and-ledger.md)) + **S3** (artifacts, audit with Object Lock); **CloudWatch** (traces, cost) |
| **Evals** (beside the pipeline) | Datasets in **S3**; runner as a **Lambda durable function**; scoring with **AgentCore Evaluations**; canary by the orchestrator; online evals + **CloudWatch** alarms → promote or roll back ([04 §3.10](04-platform-core.md)) |
| **Ship** | **CodeBuild** (image, SBOM, signing with **KMS**) → **ECR** (store and scan) → Deploy through a Cloud Pack |

![Software Factory on AWS: a request enters through GitHub or the Console, a Lambda durable function runs four stages (Define, Design, Build, Ship), and each stage does the work, passes a gate and ships](../diagrams/aws-architecture.svg)

The [README](../../README.md#architecture) explains each number. Editable source: [aws-architecture.drawio](../diagrams/aws-architecture.drawio) (open it in [draw.io](https://app.diagrams.net)). To keep it readable, the diagram leaves out WAF, networking and the feedback loop into Evals.

### Components
- **Scheduler:** a Lambda function that decides which waiting work starts next, within AWS limits and fairly between projects ([13](13-scaling.md)).
- **Orchestrator:** **AWS Lambda durable functions** ([ADR-0007](../adr/0007-orchestration-lambda-durable-functions.md)). Each Pipeline Run is one durable execution written in Python; each Stage is a child context; human gates are *callbacks* that can wait for days with no compute charge. Gives checkpoints, retries, timeouts and resume.
- **Agent Runner:** starts agents inside a fresh isolated session per task (AgentCore Runtime session, or a Docker container in the `local` flavor), with:
  - a role prompt (from the stage) plus context (from the Stack Pack and earlier artifacts)
  - a per-step **tool allow-list** (e.g. the Coder cannot touch cloud credentials; only the Infrastructure and Deploy steps can)
  - token and cost budgets, wall‑clock limits, and full trace capture.
- **Tool layer:** capabilities exposed as **MCP servers**, so agents use the same interface whatever the stack or cloud.
- **Gate Engine:** runs Layer 1 checks, calls the reviewer agent, builds the human review packet, applies policy, and records the decision.
- **Pack Registry:** versioned Stack and Cloud Packs (see §6).
- **Factory Console:** pipeline view, review inbox, artifact diffs, agent traces, cost dashboard, policy editor.
- **Audit Log:** append‑only record of every agent action, tool call, gate decision and approver identity.

### Source of truth
- **Git** holds all human‑readable artifacts (specs, ADRs, code, IaC, pipeline config). Each stage works on a branch and opens a PR, so the human gate *can be* the PR review.
- **DynamoDB** holds run state, gate decisions and indexes. **The object store** holds large logs and reports.

---

## 6. Extensibility: "any project, any cloud"

### Stack Pack (example; full design and the first pack `stack-python-fastapi` in [09-stack-packs.md](09-stack-packs.md))
```
stack-python-fastapi/
  pack.yaml            # name, version, supported project types
  templates/           # scaffold (cookiecutter / copier)
  commands.yaml        # install, build, lint, test, coverage, package
  conventions.md       # coding standards injected into agent context
  rubrics/             # reviewer rubrics per stage
  checks/              # extra deterministic checks
```

### Cloud Pack (example: `cloud-aws-ecs`)
```
cloud-aws-ecs/
  pack.yaml            # provider, services used, regions
  iac/                 # OpenTofu/Terraform modules (or Pulumi)
  deploy.yaml          # strategy: rolling | blue-green | canary
  auth.yaml            # OIDC workload identity → short-lived role
  policies/            # infrastructure rules, scanner YAML (e.g. no public buckets, tagging)
  cost.yaml            # estimator config (e.g. Infracost)
```

**Portability approach:** the Architect agent writes an **abstract deployment spec** (services, datastores, queues, scaling, SLOs). The chosen Cloud Pack maps it to concrete resources. Changing cloud means changing packs, not redesigning the product.

Initial pack set (proposed): Stacks: Node/TS API, Python API, React SPA. Clouds: AWS (ECS/Lambda), GCP (Cloud Run), Azure (Container Apps), generic Kubernetes (Helm).

---

## 7. Security and safety

- **Least privilege per agent:** tool allow‑lists by stage; sandboxed file system and network (egress allow‑list).
- **No long‑lived cloud keys:** OIDC/workload identity with short‑lived, environment‑scoped roles; prod credentials issued only after the prod gate is approved.
- **Secrets** never enter prompts or repos; they are injected at runtime from Vault/KMS and redacted in traces.
- **Prompt‑injection defence:** content from repos, issues and web pages is treated as data; high‑risk tools need a gate.
- **Separation of duties:** the producer agent and reviewer agent are separate; human approvers cannot approve their own Work Item for prod.
- **Supply chain:** SBOM, signed artifacts (Sigstore/cosign), pinned dependencies, SLSA provenance.

## 8. Observability and cost
- OpenTelemetry traces across orchestrator, agents and tools; every agent run is linked to its Work Item.
- Metrics: lead time per stage, gate pass rate on first attempt, rework loops, human wait time, cost per Work Item.
- Budgets per project and per run, with hard stops.

---

## 9. Proposed tech stack (recommendation)

| Area | Choice | Why |
|---|---|---|
| Core language | **Python 3.12+** (uv workspaces; FastAPI, Pydantic, Lambda durable execution SDK); **TypeScript/React for the Console only** | [ADR-0005](../adr/0005-python-core-language.md) |
| Workflows | **Lambda durable functions** | Durable, long‑running human waits, retries; serverless |
| Agents | Plain model calls now; an SDK that works with many models once agents need MCP tools | [ADR-0011](../adr/0011-any-model-through-bedrock.md) |
| Policy | **Cedar** (who may do what); gate rules in the Python Gate Engine; infrastructure rules in **Checkov** | See [04 §3.8](04-platform-core.md) |
| IaC | **OpenTofu/Terraform** first, Pulumi optional | Widest multi‑cloud coverage |
| Hosting | **AWS**: Lambda + API Gateway (control plane, [ADR-0008](../adr/0008-control-plane-lambda-api-gateway.md)), **AgentCore** (runtime, gateway, memory, identity, observability), DynamoDB, S3, Secrets Manager/KMS, EventBridge ([ADR-0001](../adr/0001-aws-hosting-marketplace-open-core.md)) | No always‑on servers |
| Models | **Any model in Amazon Bedrock**, chosen in a settings file ([ADR-0011](../adr/0011-any-model-through-bedrock.md)) | Data and token billing stay in the customer's AWS account |
| Data | **DynamoDB** + S3 ([ADR-0009](../adr/0009-dynamodb-records-and-ledger.md)) | Serverless; no connections to manage |
| Sandboxes | AgentCore Runtime (`agentcore`), Docker (`local`) | See [04 §2](04-platform-core.md) |
| Console | React + TypeScript (client generated from the API's OpenAPI spec) | The only TypeScript component |

## 10. Repo layout (proposed)
Built so far: `cli`, `console`, `services/orchestrator`, `services/api`, `services/agent_runtime`, `deploy/aws`, `policies/gates`, and in `packages`: `sf_core`, `sf_core_sdk`, `sf_gate_engine`, `sf_agents`, `sf_evals`, `sf_providers_local` and `sf_providers_agentcore` (Bedrock, AgentCore Runtime and traces).

```
softwarefactory/                 # public GitHub repo, Apache-2.0
  pyproject.toml                 # uv workspace root
  services/
    api/                         # FastAPI: public API
    orchestrator/                # Lambda durable functions (pipeline, gates, intake) + short Lambda handlers
    gateway/                     # MCP Tool Gateway (used by local; agentcore uses AgentCore Gateway)
  cli/                           # `sf` CLI (Typer)
  console/                       # React + TypeScript web UI
  packages/
    sf_core/                     # domain model + artifact schemas (Pydantic)
    sf_core_sdk/                 # provider Protocols + conformance test suite
    sf_providers_agentcore/      # AgentCore, Bedrock, DynamoDB, EventBridge… (only place boto3 is allowed)
    sf_providers_local/          # Docker sandboxes, fake models, file vault
    sf_gate_engine/
    sf_context/                  # Context Engine
    sf_memory/                   # governed memory layer
    sf_evals/
    sf_agents/                   # stage agent definitions + prompts
    sf_tools/                    # built-in MCP tools
    sf_pack_sdk/
  packs/  stacks/…  clouds/…
  pipelines/                     # pipeline templates (YAML)
  policies/  cedar/…  gates/…  infrastructure/…
  deploy/
    compose/                     # local flavor
    aws/                         # CDK app (Python); also makes the quick-start
  docs/  design/…  adr/…
```

---

## 11. Roadmap

See the single roadmap: [roadmap.md](roadmap.md).

---

## 12. Open decisions
1. ~~**Core language**~~ → **Decided:** Python ([ADR-0005](../adr/0005-python-core-language.md)).
2. ~~**First Stack Pack and first cloud**~~ → **Decided:** Python/FastAPI API Stack Pack; AWS Cloud Pack first (ECS or Lambda chosen in P2).
3. ~~**Human review surface for v1**~~ → **Decided:** GitHub PRs in P1; Console review inbox in P3.
4. ~~**Hosting of the factory itself**~~ → **Decided:** open source Community edition in the user's AWS account with AgentCore; commercial options later. See [ADR-0006](../adr/0006-community-first-fully-open-source.md).
5. ~~**Default human‑review strictness**~~ → **Decided:** human approval at every gate by default; looser gate modes (human on exception, automated) are opt‑in under org guardrails.
