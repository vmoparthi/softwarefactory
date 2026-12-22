# Software Factory — Roadmap (single source of truth)

> This is the **only** roadmap. Other design docs link here instead of keeping their own.
> Decisions: [ADR-0001](../adr/0001-aws-hosting-marketplace-open-core.md) (AWS) · [ADR-0002](../adr/0002-agentcore-first-provider-flavors.md) (provider flavors) · [ADR-0009](../adr/0009-dynamodb-records-and-ledger.md) (DynamoDB; replaces ADR-0003 Postgres) · [ADR-0007](../adr/0007-orchestration-lambda-durable-functions.md) (Lambda durable functions; replaces ADR-0004 Temporal) · [ADR-0005](../adr/0005-python-core-language.md) (Python) · [ADR-0006](../adr/0006-community-first-fully-open-source.md) (**Community first, fully open source, AgentCore on AWS**) · [ADR-0008](../adr/0008-control-plane-lambda-api-gateway.md) (control plane on Lambda + API Gateway) · [ADR-0010](../adr/0010-four-stages-and-simpler-platform.md) (**four stages, simpler platform**)

## Phases at a glance

| Phase | Theme | Flavors | Release | Exit criteria |
|---|---|---|---|---|
| **P0** | Design | — | — | Design docs, domain model, threat model and ADRs approved |
| **P1** | Walking skeleton | `local` + `agentcore` | Internal; repo public as pre‑alpha | One Work Item goes from idea to merged PR through Define, Design and Build, on both flavors; about 20 eval cases |
| **P2** | Full SDLC + enterprise foundations on AWS | `local` + `agentcore` | **Community public beta** | One‑command AWS install; a sample app *and* an onboarded existing repo deployed to staging; SSO and multi‑tenancy working |
| **P3** | Community 1.0 | `local` + `agentcore` | **Community 1.0** | Compliance packs and evidence export; Console review inbox; same app deployed to two clouds by switching only the Cloud Pack; HA reference deployment |
| **P4** | Scale, ecosystem, commercial | `local` + `agentcore` | Commercial offering (to decide) | Public pack marketplace; commercial model live |

---

## P0: Design (now)
- Architecture, capabilities, AWS deployment, Platform Core ([01](01-architecture.md)–[04](04-platform-core.md))
- Design review and gap register ([05](05-design-review.md)), threat model ([06](06-security-threat-model.md)), domain model ([07](07-domain-model.md)), P1 gap designs ([08](08-p1-gaps-design.md)), Stack Packs ([09](09-stack-packs.md)), intake and triggers ([10](10-intake-and-triggers.md)), code to build ([11](11-code-to-build.md))
- Solo users, database changes, app secrets ([12](12-solo-migrations-secrets.md)); scaling ([13](13-scaling.md))
- ADR-0001 … ADR-0013

## P1: Walking skeleton (Python)
**Built so far:** the shared models, provider interfaces with a conformance suite, the Gate Engine, the stage agents with a **fake** model, the durable pipeline for Define → Design → Build, OpenTelemetry traces (optionally sent to AgentCore Observability), a Docker sandbox for generated tests, a connection to any Amazon Bedrock model, `sf demo`, `sf new`, `sf trace` and `sf console`, a web Console for one person on their own computer. `sf eval` runs 24 test cases for the agents ([guide](../guides/evals.md)); they have not been run with real models yet. A CDK project deploys the Define and Design agents to AgentCore Runtime ([guide](../guides/agentcore-trial.md)); it has not been deployed yet. On a laptop, records are in SQLite and the pipeline runs on the AWS durable execution test runner. That needs no Docker or AWS account; SAM local and DynamoDB Local come with the `agentcore` flavor.

**Next:** a first run with real models ([guide](../guides/first-run.md)), then the test cases with real models, then scoring with AgentCore Evaluations ([ADR-0012](../adr/0012-traces-and-evals-on-agentcore.md)), then GitHub pull requests, then AWS ([spike 01](../spikes/spike-01-agentcore.md)). The factory refuses a real model without a sandbox.

**Platform Core**
- Provider `Protocol`s + pytest conformance suite (runs against `local` and `agentcore`)
- **`local` flavor:** Docker sandboxes, SAM local for durable functions, DynamoDB Local, fake + real model providers, our MCP Gateway
- **`agentcore` flavor:** AgentCore Runtime sessions, AgentCore Gateway (git, GitHub, test tools), AgentCore Memory (run + project scope), AgentCore Identity for agent runs, Bedrock Model Gateway with cost tags and budgets, CloudWatch/OTel traces
- Orchestration with Lambda durable functions; Gate Engine with three layers and **gate modes** (human approval by default); Cedar tool‑call checks; gate rules in Python; audit log
- Feedback Ledger + rework and reroute loops
- **Evals from the start:** about 20 test cases for the three stages, run before any agent, prompt or model change. CI uses prepared answers
- DynamoDB tables for records, Feedback Ledger and locks
- **Work queue** (basic) and one shared GitHub client; **load test with 5 agents** ([13](13-scaling.md))
- `solo` policy profile, so one person can use the factory ([12 §1](12-solo-migrations-secrets.md))

**Delivery**
- Stages: **Define → Design → Build**, with full gates and one coder agent per Work Item
- Build includes tests, secret and dependency scans, and the independent AI reviewer
- Human review via GitHub PRs: one PR per Work Item, step checks, one approval, merge by the GitHub App ([11](11-code-to-build.md))
- Intake: CLI/API and GitHub issue label / `/factory` command ([10](10-intake-and-triggers.md))
- Stack Packs: `stack-python-fastapi` + the `stack-generic` fallback so any project can run ([09](09-stack-packs.md))
- Artifact schemas (Pydantic) for those three stages

**Interfaces**
- FastAPI public API on Lambda + API Gateway, and the `sf` CLI
- Login: Cognito (AWS) / local dev user

**Open source setup:** public repo, Apache‑2.0, CONTRIBUTING, DCO, security policy, CI.

**Spike in week 1:** AgentCore Runtime running a coding agent against a sample repo; check session limits, image size, quotas, egress control, Gateway/Cedar and Memory isolation (gap B3). Plan: [spike-01-agentcore.md](../spikes/spike-01-agentcore.md).

## P2: Full SDLC + enterprise foundations on AWS → Community public beta
**Delivery**
- **Ship** stage: package, infrastructure, deploy to staging, with Infra and Release agents
- Deeper Build checks: full security scans, threat model changes, tests mapped to acceptance criteria
- Packaging on merge: CodeBuild, SBOM, signing, ECR scanning; merge queue; customer CI integration ([11](11-code-to-build.md))
- **Onboarding pipeline** for existing repos + brownfield mode
- AWS Cloud Pack (ECS or Lambda); dev and staging; deploy and rollback; IaC plan gates; cross‑account STS; deploy locks
- Database migrations and per‑environment secrets for built apps ([12](12-solo-migrations-secrets.md))
- Concurrency handling: merge queue; parallel coders for large work only
- Fair work queue with priorities and a review limit; **load test with 25 agents** ([13](13-scaling.md))
- Intake: correlation and de‑duplication, Triage agent, trigger rules with limits and confirmation; schedules, CVE feed, Jira

**Platform Core**
- Code Interpreter, Browser and CodeBuild tools
- Governed memory and the feedback ladder
- Delegation + token vault (GitHub, Jira)
- Larger eval suites and AI reviewer calibration
- EventBridge events, webhooks, triggers
- Scanning (SAST, SCA, secrets, IaC, container)

**Enterprise foundations (open source)**
- **SSO** (SAML/OIDC via the user's IdP or Cognito)
- **Multi‑tenancy:** orgs and workspaces, tenant isolation, quotas
- **Guardrails:** org policies lower levels can't weaken; RBAC

**Install**
- CloudFormation quick‑start, made from our CDK app ([ADR-0013](../adr/0013-deploy-with-aws-cdk.md)), with **pre‑flight checks**
- `docker compose` for `local`
- Pack SDK; signed releases

## P3: Community 1.0
**Trust and compliance (open source)**
- SCIM, ABAC, waivers, risk scoring
- **Compliance Policy Packs** (e.g. SOC 2, HIPAA baselines) + evidence export
- Online evals and agent canaries

**Delivery**
- 2nd and 3rd Cloud Packs (GCP, Azure or Kubernetes), 2nd Stack Pack
- Preview environments, drift detection, prod deploys with two‑person rule
- GitOps deploys through existing tools (Argo CD)

**Experience and operations**
- Console for teams on AWS, with sign-in and a shared review inbox (a local version for one person exists since P1); Slack/Teams approvals
- DORA and value metrics; chargeback reports
- HA reference deployment, backup/DR runbooks, upgrade path (N‑1 → N), support bundle export
- Blueprints

**Before 1.0:** **load test with 100 agents** ([13 §5](13-scaling.md)), external pen test and red‑team exercise (06 §6).

## P4: Portability, scale, ecosystem, commercial
- Commercial offering (decide after traction): Marketplace listing with support/SLA, managed SaaS, support contracts, certified packs
- Multi‑region; data residency
- Public pack marketplace; certified publishers
- Incident automation; learning from reviews at org scale
- More project types: mobile, data/ML, UI/UX design stage
- IDE plugin
- Dogfooding: the factory builds the factory

## Paused, with no date
Each has a condition for coming back in [ADR-0010](../adr/0010-four-stages-and-simpler-platform.md).
- Running outside AWS (the `oss` flavor)
- Vector search over code (S3 Vectors)
- Live Console updates over WebSocket

**Parked:** Amazon Bedrock Gateway and smart routing are in gated preview. Look again when they are generally available ([ADR-0011](../adr/0011-any-model-through-bedrock.md)).
