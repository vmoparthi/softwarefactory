# Software Factory — Platform Capabilities (v0.1 draft)

> Companion to [01-architecture.md](01-architecture.md). That doc describes *how one pipeline works*. This doc describes *what the platform offers*: the capabilities that many teams, projects, stacks and clouds build on.
>
> The shared agent services (orchestration, runtime, models, tools, context, memory, evaluation, identity, policy, governance, observability & cost, events) are grouped and designed in detail as the **Platform Core** in [04-platform-core.md](04-platform-core.md). Where this doc and 04 differ, 04 is newer.

## 1. Platform thinking: product vs platform

| A tool would… | The platform instead… |
|---|---|
| Run one fixed pipeline | Offers pipeline building blocks that tenants compose and version |
| Ship built‑in agents | Hosts an **agent runtime** where first‑party and third‑party agents run under the same controls |
| Support a few stacks and clouds | Defines **extension contracts** (Packs) so the ecosystem adds stacks, clouds, policies and tools |
| Have one UI | Is **API‑first**; Console, CLI, IDE and chat are clients of the same public API |
| Serve one team | Is **multi‑tenant**: orgs, workspaces, quotas, isolation, billing |
| Hard‑code review rules | Treats **governance as a configurable service**: policy‑as‑code, waivers, audit |

### Platform principles
1. **API‑first and event‑driven:** every action is an API call, every state change is an event.
2. **Everything as code:** pipelines, gates, policies, environments and packs are versioned files.
3. **Extensible by contract:** the core is small and stable; variety lives in Packs.
4. **Humans stay accountable:** agents propose, gates decide, people approve.
5. **Secure by default and isolated per tenant:** least privilege, zero long‑lived credentials.
6. **Observable and measurable:** every run, gate, agent and token is traceable and has a cost.
7. **Portable:** no lock‑in to one cloud, one SCM or one model provider; runs as SaaS or self‑hosted.

---

## 2. Personas

| Persona | Uses the platform to… |
|---|---|
| **Requester / Product owner** | Submit ideas and Work Items, approve requirements, track delivery |
| **Engineer / Reviewer** | Review agent output at gates, take over when needed, tune prompts and context |
| **Architect** | Approve designs, set reference architectures and standards |
| **Platform engineer** | Connect clouds, define environments, author Cloud Packs, run the factory |
| **Security & Compliance** | Define policies, approve risky changes, collect audit evidence |
| **Release owner** | Approve production promotions, manage rollbacks |
| **Tenant admin** | Manage users, roles, SSO, budgets, model providers |
| **Pack author (ecosystem)** | Build and publish Stack, Cloud, Agent, Policy and Tool Packs |

---

### How this doc maps to the Platform Core pillars ([04](04-platform-core.md))
This doc lists *what users get*; doc 04 defines the *shared services* that deliver it. Delivery (D1–D6), Ecosystem and Experience capabilities are built **on top of** the pillars.

| Capability groups here | Platform Core pillar(s) in 04 |
|---|---|
| D2 Pipeline Orchestration | 1 Orchestration |
| I1 Agent Runtime | 2 Isolated Runtime |
| I2 Model Gateway | 3 Models |
| Tool Packs, MCP tools (I1) | 4 Tools (Tool Gateway) |
| I3 Knowledge & Context | 5 Context |
| I3 project memory (expanded in 04) | 6 Memory |
| I4 Agent Evaluation | 10 Evaluation (Trust group) |
| F1 Tenancy & Identity, F4 Secrets & Credentials | 7 Identity |
| G2 Policy‑as‑Code | 8 Policy |
| G1 Gates, G3 Security & Compliance, G4 Audit | 9 Governance |
| F6 Observability & FinOps | 11 Observability & Cost |
| F5 Eventing & Webhooks, F2 Integrations Hub | 12 Events & Integration |
| F3 Artifact & Source Management | Supporting service (git + object store), used by all pillars |

---

## 3. Capability map

```mermaid
flowchart TB
  subgraph EXP[Experience layer]
    E1[Console] --- E2[CLI] --- E3[Public API & SDKs] --- E4[IDE plugin] --- E5[Chat: Slack/Teams] --- E6[Review inbox]
  end
  subgraph DEL[Delivery capabilities]
    D1[Intake & Work Mgmt] --- D2[Pipeline Orchestration] --- D3[Build, Test & Quality] --- D4[Infra & Environments] --- D5[Release & Deploy] --- D6[Operate & Feedback]
  end
  subgraph INT[Intelligence capabilities]
    I1[Agent Runtime] --- I2[Model Gateway] --- I3[Knowledge & Context] --- I4[Agent Evaluation]
  end
  subgraph GOV[Trust capabilities]
    G1[Gates & Approvals] --- G2[Policy-as-Code] --- G3[Security & Compliance] --- G4[Audit & Evidence]
  end
  subgraph FND[Foundation]
    F1[Tenancy & Identity] --- F2[Integrations Hub] --- F3[Artifact & Source Mgmt] --- F4[Secrets & Credentials] --- F5[Eventing & Webhooks] --- F6[Observability & FinOps]
  end
  subgraph ECO[Ecosystem]
    X1[Pack SDK] --- X2[Pack Registry / Marketplace] --- X3[Templates & Blueprints]
  end
  EXP --> DEL
  DEL --> INT
  DEL --> GOV
  INT --> GOV
  DEL --> FND
  INT --> FND
  GOV --> FND
  ECO -.extends.-> DEL & INT & GOV
```

Phase key: **P1** walking skeleton · **P2** full SDLC on one cloud · **P3** multi‑cloud plus console · **P4** scale and ecosystem.

---

### 3.1 Foundation

#### F1. Tenancy & Identity
| Capability | Description | Phase |
|---|---|---|
| Org → Workspace → Project hierarchy | Settings, policies and budgets inherited down the tree | P1 |
| Authentication | Email/OIDC login; SSO (SAML/OIDC); SCIM provisioning | P1 / P3 |
| RBAC + ABAC | Roles (admin, maintainer, architect, release‑owner…) plus attribute rules (env = prod) | P1 / P3 |
| Agent identities | Each agent run gets its own scoped identity, separate from human users | P1 |
| Quotas & budgets | Limits on runs, concurrency, tokens and spend per tenant | P2 |
| Tenant isolation | Separate data, sandboxes, secrets and network per tenant | P2 |

#### F2. Integrations Hub
| Capability | Description | Phase |
|---|---|---|
| SCM connectors | GitHub, GitLab, Bitbucket, Azure Repos (repos, PRs, checks, reviews) | P1 (GitHub) / P3 |
| Work tracker connectors | Jira, Linear, Azure Boards, GitHub Issues (two‑way sync of Work Items) | P3 |
| Chat connectors | Slack, Teams: notifications and approve/reject actions | P3 |
| CI connectors | Use existing CI (GitHub Actions, GitLab CI, Jenkins) or the built‑in runner | P2 |
| Observability connectors | Datadog, Grafana/Prometheus, CloudWatch, PagerDuty | P4 |

#### F3. Artifact & Source Management
| Capability | Description | Phase |
|---|---|---|
| Repo provisioning | Create repos from templates with branch protection and CODEOWNERS | P1 |
| Artifact store | Versioned storage for specs, reports, review packets and logs | P1 |
| Package & image registry integration | OCI registries, npm, PyPI, Maven | P2 |
| Provenance | SBOM, signing (cosign), SLSA attestations linked to Work Items | P2 |
| Traceability graph | Requirement → design → task → commit → test → deploy links | P2 |

#### F4. Secrets & Credentials
| Capability | Description | Phase |
|---|---|---|
| Secret store | Vault / cloud KMS integration; runtime injection; redaction in logs and traces | P1 |
| Workload identity | OIDC federation to clouds; short‑lived, environment‑scoped credentials | P2 |
| Bring‑your‑own model keys | Tenants supply their own model provider keys | P3 |
| Rotation & access review | Scheduled rotation, usage reports | P4 |

#### F5. Eventing & Webhooks
| Capability | Description | Phase |
|---|---|---|
| Event bus | Every state change published (see §5) | P1 |
| Outbound webhooks | Tenants subscribe to events | P2 |
| Triggers | Start pipelines from events: issue labelled, schedule, alert fired, dependency CVE | P2 |

#### F6. Observability & FinOps
| Capability | Description | Phase |
|---|---|---|
| Distributed tracing | OpenTelemetry across API → orchestrator → agent → tool | P1 |
| Agent run replay | Full prompt, tool call and output timeline for each run | P1 |
| Cost tracking | Tokens, compute and cloud cost per run, Work Item, project and tenant | P2 |
| Delivery metrics | DORA metrics, stage lead time, gate first‑pass rate, human wait time | P3 |
| Chargeback & billing | Usage metering for SaaS billing or internal chargeback | P4 |

---

### 3.2 Delivery capabilities

#### D1. Intake & Work Management
| Capability | Description | Phase |
|---|---|---|
| Idea intake | Natural‑language request → clarifying Q&A → structured Work Item | P1 |
| Work Item types | New project, feature, bug, hotfix, refactor, upgrade, migration | P1 / P2 |
| Prioritisation & queueing | Backlog, priorities, concurrency limits per project | P2 |
| Portfolio view | All projects, runs, gates waiting, blockers | P3 |

#### D2. Pipeline Orchestration
| Capability | Description | Phase |
|---|---|---|
| Pipeline definition language | YAML DAG of stages, conditions and parallelism; templates and inheritance | P1 |
| Durable execution | Pause, resume and retry; survives restarts; waits days for humans | P1 |
| Rework loops | Gate findings sent back to agents with loop limits and escalation | P1 |
| Partial and entry‑point runs | Start at any stage (e.g. hotfix starts at Build) | P2 |
| Parallel fan‑out | One coder agent by default; several on independent tasks for large work, then merge | P2 |
| Pipeline versioning | Running pipelines keep their version; safe upgrades | P2 |
| Human takeover | A person edits an artifact in place, then hands back to the agents | P2 |

#### D3. Build, Test & Quality
| Capability | Description | Phase |
|---|---|---|
| Build execution | Stack Pack commands run in isolated runners; caching | P1 |
| Test generation & execution | Unit, integration and e2e tests; acceptance criteria → tests mapping | P2 |
| Quality checks | Lint, format, coverage, complexity, duplication | P1 |
| Ephemeral preview environments | Per‑PR environment for testing and human review | P3 |
| Performance testing | Load tests against SLO targets | P4 |

#### D4. Infrastructure & Environments
| Capability | Description | Phase |
|---|---|---|
| Cloud account connection | Onboard AWS, GCP, Azure and Kubernetes clusters with least‑privilege roles | P2 |
| Environment model | dev / staging / prod (custom) with promotion order and protection rules | P2 |
| Abstract deployment spec | Cloud‑neutral description of services, data, queues, scaling and SLOs | P2 |
| IaC generation & plan | Cloud Pack modules + plan diff in the review packet | P2 |
| Drift detection | Compare live infrastructure to code; open Work Items for drift | P3 |
| Cost estimation | Pre‑deploy cost delta as a gate check | P2 |

#### D5. Release & Deployment
| Capability | Description | Phase |
|---|---|---|
| Deploy strategies | Rolling, blue‑green, canary from the Cloud Pack | P2 |
| Promotion workflows | Gated promotion between environments | P2 |
| Automated verification | Smoke tests, health checks, canary analysis against SLOs | P2 / P3 |
| Rollback | One‑click and automatic rollback | P2 |
| Release notes | Generated from linked Work Items and commits | P2 |
| Feature flags integration | LaunchDarkly, OpenFeature | P4 |

#### D6. Operate & Feedback
| Capability | Description | Phase |
|---|---|---|
| Alert → Work Item | Incidents become triaged Work Items with context | P4 |
| Incident assistant | Agent gathers logs, recent deploys and likely cause | P4 |
| Maintenance automation | Dependency upgrades, CVE patches, runtime upgrades as scheduled pipelines | P3 |
| User feedback ingestion | Feedback channels → requirements backlog | P4 |

---

### 3.3 Intelligence capabilities

#### I1. Agent Runtime
| Capability | Description | Phase |
|---|---|---|
| Agent definitions | Role prompt, tools, model, budget and output schema, all as code | P1 |
| Sandboxed execution | Container per run locally → AgentCore microVM in production; egress allow‑list | P1 |
| Tool access via MCP | Standard tool interface; per‑stage allow‑lists | P1 |
| Structured outputs | Agents return typed artifacts the platform can validate | P1 |
| Budgets & guardrails | Token, time and cost caps; forbidden actions; prompt‑injection defences | P1 |
| Multi‑agent patterns | Planner/worker, producer/reviewer, debate for high‑stakes decisions | P2 |

#### I2. Model Gateway
| Capability | Description | Phase |
|---|---|---|
| Model routing | Choose model per stage and task (deep reasoning for design, faster for routine tasks) | P2 |
| Provider abstraction | One interface; support for multiple providers and self‑hosted models | P3 |
| Rate limiting & fallback | Retries, fallbacks, per‑tenant limits | P2 |
| Prompt caching & cost control | Reuse stable context to cut cost and latency | P2 |
| Data controls | PII redaction, data‑residency routing, zero‑retention options | P3 |

#### I3. Knowledge & Context
| Capability | Description | Phase |
|---|---|---|
| Codebase understanding | Indexing and search of repos for agents | P2 |
| Org standards | Coding standards, reference architectures, ADRs injected as context | P1 |
| Project memory | Decisions, past review feedback and lessons learned per project | P2 |
| Learning from reviews | Repeated human corrections become rules or rubric updates (with approval) | P4 |

#### I4. Agent Evaluation & Quality
| Capability | Description | Phase |
|---|---|---|
| Eval suites | Benchmark tasks per agent and stage; run on every prompt or model change | P1 (about 20 cases) / P2 |
| Quality metrics | First‑pass gate rate, rework loops, human override rate per agent | P3 |
| Safe rollout | Canary new agent versions on a share of runs | P4 |

---

### 3.4 Trust capabilities

#### G1. Gates & Approvals
| Capability | Description | Phase |
|---|---|---|
| Three‑layer gates | Automated checks → AI reviewer → human review | P1 |
| Review packets | Diff, check results, AI findings, risk summary, trace links | P1 |
| Approval routing | By role, CODEOWNERS, environment; N‑of‑M approvers; two‑person rule | P1 / P3 |
| SLAs & escalation | Reminders, escalation, delegation when approvers are away | P2 |
| Waivers | Time‑limited, justified exceptions, all audited | P3 |
| Risk scoring | Change risk computed from size, blast radius and environment, driving gate strictness | P3 |

#### G2. Policy‑as‑Code
| Capability | Description | Phase |
|---|---|---|
| Gate policies | Per org, workspace, project and stage; inherited and overridable within limits | P1 |
| Infrastructure policies | Scanner rules (Checkov) on IaC plans (e.g. no public storage, required tags) | P2 |
| Org guardrails | Rules lower levels cannot weaken (e.g. prod always needs two humans) | P2 |
| Policy testing | Unit tests and dry runs for policy changes | P3 |

#### G3. Security & Compliance
| Capability | Description | Phase |
|---|---|---|
| Scanning | SAST, SCA, secret, container and IaC scanning | P2 |
| Threat modelling | Agent‑maintained threat model updated with each design change | P2 |
| Compliance frameworks | Map controls to SOC 2, ISO 27001, HIPAA, PCI; continuous evidence | P4 |
| Licence compliance | Dependency licence allow/deny lists | P2 |

#### G4. Audit & Evidence
| Capability | Description | Phase |
|---|---|---|
| Immutable audit log | Every agent action, tool call, gate decision and approver | P1 |
| Evidence export | Auditor‑ready reports per release or time range | P3 |
| Retention controls | Configurable retention and legal hold | P4 |

---

### 3.5 Ecosystem

| Capability | Description | Phase |
|---|---|---|
| **Pack types** | Stack, Cloud, Agent, Policy, Tool (MCP), Pipeline and Blueprint Packs | P1 (Stack) → P3 |
| **Pack SDK** | Schemas, local test harness, conformance tests, `sf pack init/test/publish` | P2 |
| **Pack Registry** | Versioned, signed packs; private (per org) and public | P2 / P4 |
| **Blueprints** | Full starter solutions (e.g. "SaaS web app on AWS", "Event pipeline on GCP") combining packs | P3 |
| **Compatibility & certification** | Semantic versioning, compatibility checks, verified publisher badges | P4 |

**Pack contract summary**

| Pack type | Supplies |
|---|---|
| Stack Pack | Templates, build/test/lint commands, conventions, review checklists |
| Cloud Pack | IaC modules, deploy strategies, auth method, policies, cost estimator |
| Agent Pack | New or specialised agents (e.g. "Mobile UI Agent", "Data Migration Agent") |
| Policy Pack | Bundles of gate settings, Cedar policies and infrastructure rules (e.g. "SOC 2 baseline", "HIPAA") |
| Tool Pack | MCP servers giving agents new abilities |
| Pipeline Pack | Pipeline templates for project or Work Item types |
| Blueprint | A ready‑made combination of the above |

---

### 3.6 Experience layer

| Surface | Capabilities | Phase |
|---|---|---|
| **Public API & SDKs** | REST plus Python SDK (TypeScript SDK generated for the Console); the same API the Console uses | P1 |
| **CLI (`sf`)** | Create projects, start Work Items, approve gates, author packs | P1 |
| **Review inbox** | One queue of everything waiting on *me*, with review packets | P1 (via PRs) / P3 |
| **Console** | Portfolio, pipeline live view, traces, policies, cost dashboards, admin | P3 |
| **Chat** | Notifications and approvals in Slack/Teams; start Work Items from chat | P3 |
| **IDE plugin** | See gate status, take over tasks, review agent diffs inside the editor | P4 |

---

### 3.7 Platform operations (running the factory itself)

| Capability | Description | Phase |
|---|---|---|
| Deployment models | In the user's AWS account (AWS CDK, or a CloudFormation quick‑start made from it); Docker Compose on a laptop; managed SaaS (to decide) | P1–P2 / P4 |
| High availability | Stateless services, durable workflow store, multi‑zone | P3 |
| Backup & disaster recovery | DynamoDB, workflow history, artifact store | P3 |
| Upgrades | Zero‑downtime upgrades; workflow version compatibility | P3 |
| Data residency | Region‑pinned tenants | P4 |
| Platform SLOs | API availability, gate notification latency, run start latency | P3 |

---

## 4. Core domain resources (public API)

```
Org ─┬─ Workspace ─┬─ Project ─┬─ Environment
     │             │           ├─ WorkItem ── PipelineRun ── StageRun ─┬─ AgentRun
     │             │           │                                       ├─ Artifact
     │             │           │                                       └─ GateEvaluation ── Approval / Waiver
     │             │           └─ Policy (project level)
     │             └─ Policy (workspace level)
     ├─ User / Group / Role / AgentIdentity
     ├─ Connection (SCM, cloud, tracker, chat, model provider)
     ├─ Secret
     ├─ Budget
     └─ PackInstallation ── Pack (from Registry)
```

## 5. Platform events (examples)

`workitem.created` · `pipeline.started` · `stage.started` · `agent.run.completed` · `artifact.published` · `gate.checks.failed` · `gate.ai_review.completed` · `gate.awaiting_human` · `gate.approved` · `gate.rejected` · `gate.escalated` · `deploy.started` · `deploy.succeeded` · `deploy.rolled_back` · `budget.threshold_reached` · `policy.violated` · `pack.installed`

---

## 6. Capability roadmap summary

Phase tags (P1–P4) in the tables above follow the single roadmap: [roadmap.md](roadmap.md).

## 7. Open questions
1. ~~**Business model**~~ → **Decided:** a product sold to other companies: open source Community, Enterprise on AWS Marketplace deployed in the customer's account, SaaS later. See [03](03-aws-deployment-and-distribution.md) and ADR-0001.
2. **Build vs integrate CI:** a built‑in runner, or always delegate to the tenant's existing CI?
3. **Model provider strategy:** Bedrock is the default (ADR-0001); still open: how provider‑neutral the gateway is in P1.
4. **Marketplace openness:** curated first‑party packs only at first, or open publishing?
