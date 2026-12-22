# Software Factory — Roadmap (single source of truth)

> This is the **only** roadmap. Other design docs link here instead of keeping their own.
> Decisions: [ADR-0001](../adr/0001-aws-hosting-marketplace-open-core.md) (AWS) · [ADR-0002](../adr/0002-agentcore-first-provider-flavors.md) (provider flavors) · [ADR-0009](../adr/0009-dynamodb-records-and-ledger.md) (DynamoDB; replaces ADR-0003 Postgres) · [ADR-0007](../adr/0007-orchestration-lambda-durable-functions.md) (Lambda durable functions; replaces ADR-0004 Temporal) · [ADR-0005](../adr/0005-python-core-language.md) (Python) · [ADR-0006](../adr/0006-community-first-fully-open-source.md) (**Community first, fully open source, AgentCore on AWS**) · [ADR-0008](../adr/0008-control-plane-lambda-api-gateway.md) (control plane on Lambda + API Gateway)

## Phases at a glance

| Phase | Theme | Flavors | Release | Exit criteria |
|---|---|---|---|---|
| **P0** | Design | — | — | Design docs, domain model, threat model and ADRs approved |
| **P1** | Walking skeleton | `local` + `agentcore` | Internal; repo public as pre‑alpha | One Work Item goes from idea to merged PR through 3 gated stages, on both flavors |
| **P2** | Full SDLC + enterprise foundations on AWS | `local` + `agentcore` | **Community public beta** | One‑command AWS install; a sample app *and* an onboarded existing repo deployed to staging; SSO and multi‑tenancy working |
| **P3** | Community 1.0 | `local` + `agentcore` (+ `oss` started) | **Community 1.0** | Compliance packs and evidence export; Console review inbox; same app deployed to two clouds by switching only the Cloud Pack; HA reference deployment |
| **P4** | Portability, scale, ecosystem, commercial | all | `oss` flavor GA; commercial offering (to decide) | Runs off AWS via `oss`; public pack marketplace; commercial model live |

---

## P0: Design (now)
- Architecture, capabilities, AWS deployment, Platform Core ([01](01-architecture.md)–[04](04-platform-core.md))
- Design review and gap register ([05](05-design-review.md)), threat model ([06](06-security-threat-model.md)), domain model ([07](07-domain-model.md)), P1 gap designs ([08](08-p1-gaps-design.md)), Stack Packs ([09](09-stack-packs.md)), intake and triggers ([10](10-intake-and-triggers.md)), code to build ([11](11-code-to-build.md))
- Solo users, database changes, app secrets ([12](12-solo-migrations-secrets.md))
- ADR-0001 … ADR-0009

## P1: Walking skeleton (Python)
**Platform Core**
- Provider `Protocol`s + pytest conformance suite (runs against `local` and `agentcore`)
- **`local` flavor:** Docker sandboxes, SAM local for durable functions, DynamoDB Local, fake + real model providers, our MCP Gateway
- **`agentcore` flavor:** AgentCore Runtime sessions, AgentCore Gateway (git, GitHub, test tools), AgentCore Memory (run + project scope), AgentCore Identity for agent runs, Bedrock Model Gateway with cost tags and budgets, CloudWatch/OTel traces
- Orchestration with Lambda durable functions; Gate Engine with three layers and **gate modes** (human approval by default); Cedar tool‑call checks; OPA gate policies; audit log
- Feedback Ledger + rework and reroute loops
- DynamoDB tables for records, Feedback Ledger and locks
- `solo` policy profile, so one person can use the factory ([12 §1](12-solo-migrations-secrets.md))

**Delivery**
- Stages: Requirements → Design → Implementation, with full gates
- Human review via GitHub PRs: one PR per Work Item, gate checks, one grouped approval, merge by the GitHub App ([11](11-code-to-build.md))
- Intake: CLI/API and GitHub issue label / `/factory` command ([10](10-intake-and-triggers.md))
- Stack Packs: `stack-python-fastapi` + the `stack-generic` fallback so any project can run ([09](09-stack-packs.md))
- Artifact schemas (Pydantic) for those three stages

**Interfaces**
- FastAPI public API on Lambda + API Gateway, and the `sf` CLI
- Login: Cognito (AWS) / local dev user

**Open source setup:** public repo, Apache‑2.0, CONTRIBUTING, DCO, security policy, CI.

**Spike in week 1:** AgentCore Runtime running a coding agent against a sample repo; check session limits, image size, quotas, egress control, Gateway/Cedar, Memory isolation and S3 Vectors (gap B3). Plan: [spike-01-agentcore.md](../spikes/spike-01-agentcore.md).

## P2: Full SDLC + enterprise foundations on AWS → Community public beta
**Delivery**
- All 12 stages; Test, Security, Review, Build, Infra and Release agents
- Build stage on merge: CodeBuild, SBOM, signing, ECR scanning; merge queue; customer CI integration ([11](11-code-to-build.md))
- **Onboarding pipeline** for existing repos + brownfield mode
- AWS Cloud Pack (ECS or Lambda); dev and staging; deploy and rollback; IaC plan gates; cross‑account STS; deploy locks
- Database migrations and per‑environment secrets for built apps ([12](12-solo-migrations-secrets.md))
- Concurrency handling: parallel coders, merge queue, component leases
- Intake: correlation and de‑duplication, Triage agent, trigger rules with limits and confirmation; schedules, CVE feed, Jira

**Platform Core**
- Code Interpreter, Browser and CodeBuild tools
- Retrieval on **Amazon S3 Vectors** + code index
- Governed memory and the feedback ladder
- Delegation + token vault (GitHub, Jira)
- Eval service (offline suites, AI reviewer calibration)
- EventBridge events, webhooks, triggers
- Scanning (SAST, SCA, secrets, IaC, container)

**Enterprise foundations (open source)**
- **SSO** (SAML/OIDC via the user's IdP or Cognito)
- **Multi‑tenancy:** orgs and workspaces, tenant isolation, quotas
- **Guardrails:** org policies lower levels can't weaken; RBAC

**Install**
- CloudFormation quick‑start + Terraform module with **pre‑flight checks**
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
- Console with review inbox; Slack/Teams approvals
- DORA and value metrics; chargeback reports
- HA reference deployment, backup/DR runbooks, upgrade path (N‑1 → N), support bundle export
- Blueprints
- `oss` flavor work starts (k8s sandboxes, Keycloak, OpenBao, PostgreSQL stores with pgvector, OTel/Grafana)

**Before 1.0:** external pen test and red‑team exercise (06 §6).

## P4: Portability, scale, ecosystem, commercial
- **`oss` flavor GA:** the same Community edition on any Kubernetes, other clouds, on‑prem
- Commercial offering (decide after traction): Marketplace listing with support/SLA, managed SaaS, support contracts, certified packs
- Firecracker isolation for `oss`; multi‑region; data residency
- Public pack marketplace; certified publishers
- Incident automation; learning from reviews at org scale
- More project types: mobile, data/ML, UI/UX design stage
- IDE plugin
- Dogfooding: the factory builds the factory
