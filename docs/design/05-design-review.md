# Design Review #1: Gaps and Inconsistencies (2026-12-19)

> Scope: [01](01-architecture.md) · [02](02-platform-capabilities.md) · [03](03-aws-deployment-and-distribution.md) · [04](04-platform-core.md) · [ADR-0001](../adr/0001-aws-hosting-marketplace-open-core.md) · [ADR-0002](../adr/0002-agentcore-first-provider-flavors.md)
>
> **Later update:** [ADR-0005](../adr/0005-python-core-language.md) (Python) and [ADR-0006](../adr/0006-community-first-fully-open-source.md) (Community first, fully open source) change editions, flavors and roadmap. B16 (pricing/licence enforcement) is now about the later commercial model only.
>
> **Status update (same day):** A1–A6 and B1–B5 are **resolved** (section D); B6–B10 are **designed** (section E). B11, B12, B15 and B17 are now designed or resolved, and B16 is deferred (2026‑12‑21). B13, B14 and B18–B22 remain open.
>
> Priority: **P0** = fix in the design before P1 build starts · **P1** = design during the P1 build · **P2** = before the Community public beta · **Later** = backlog

## A. Inconsistencies between docs

| # | Issue | Where | Fix | Resolution |
|---|---|---|---|---|
| A1 | Four separate roadmaps that disagree (01 P1 = "local Docker sandbox"; 04 P1 = AgentCore Runtime; 02 says self‑hosted in P1) | 01 §11, 02 §6, 03 §7, 04 §5 | Keep **one** roadmap doc (`roadmap.md`); others link to it | ✅ [roadmap.md](roadmap.md) created; other docs link to it |
| A2 | Edition table implies Community is usable from day one, but ADR‑0002 moves it to P3 | 03 §2 | Add an "available from" row | ✅ "Available from" row added to 03 §2 |
| A3 | Starter profile uses Aurora Serverless v2; the agreed default is RDS PostgreSQL for Starter, Aurora for Standard/Enterprise, standard Postgres 15+ only in code | 03 §4 | Update sizing table and service table | ✅ Fixed at the time; since replaced by DynamoDB ([ADR-0009](../adr/0009-dynamodb-records-and-ledger.md)) |
| A4 | 01 tech stack still says "Docker locally" sandboxes and generic runner pods | 01 §5, §9 | Point to 04 provider map | ✅ 01 §5 and §9 point to the 04 provider map |
| A5 | 02 capability IDs (F1…X) aren't mapped to the 12 Core pillars in 04; two overlapping taxonomies | 02 vs 04 | Add a pillar column to 02 or merge the overlapping sections into 04 | ✅ Mapping table added to 02 (before §3) |
| A6 | Agreed in discussion but not written down: Human Feedback Loop, Evaluation moved to Trust plus expanded evals, "why one Postgres" | 04 | Write them into 04 (+ ADR‑0003 for the database) | ✅ 04 §3.10 (Evaluation, moved to Trust), §3.13 (Feedback Loop); ADR-0003, since replaced by [ADR-0009](../adr/0009-dynamodb-records-and-ledger.md) |

## B. Gaps in the design

### P0: decide before building

| # | Gap | Why it matters | Proposed direction |
|---|---|---|---|
| B1 | **No local / developer flavor.** AgentCore‑first means every developer and every CI run needs AWS | Slow development, costly CI, no contributor story, no way to run the conformance suite offline | Add a third flavor, **`local`**: Docker sandboxes, Temporal dev server, Postgres, fake model provider (recorded responses) plus optional real Bedrock/Anthropic. This becomes the base of the OSS flavor later |
| B2 | **Only greenfield projects are designed.** "Any project" must include *existing* codebases | Most real customers start with existing repos | Add an **Onboarding pipeline**: connect repo → detect stack → pick or generate Stack Pack → build the code index → run a baseline of existing build and tests → draft an architecture summary → human confirms. Work Items then run against the existing code |
| B3 | **AgentCore and Bedrock limits in the customer's account:** region availability, Bedrock model access and default quotas (tokens per minute), Runtime session limits | A fresh Marketplace install can fail or throttle on day one; regions without AgentCore can't be served | Pre‑flight check in the installer (regions, model access, quotas); documented quota increase steps; per‑pillar fallback to OSS providers; note that cross‑region inference may conflict with data‑residency needs |
| B4 | **No threat model for the factory itself.** Agents can write code, change infrastructure and hold deploy rights: a high‑value target | Security is the main enterprise buying criterion | Write `06-security-threat-model.md`: prompt injection via repos/issues, malicious packs, sandbox escape, confused deputy through tools, approval spoofing, memory poisoning, secret exfiltration via model output, insider self‑approval through agents |
| B5 | **Domain state machines and artifact schemas not defined.** Work Item, Stage and Gate states; what a "spec" or "design" artifact must contain | Agents, gates and UI can't agree without them; needed for the P1 skeleton | Write `domain-model.md` with state diagrams and JSON schemas for each stage's required outputs (Definition of Done) |

### P1: design during the P1 build

| # | Gap | Proposed direction |
|---|---|---|
| B6 | **Concurrency and conflicts:** parallel coder agents editing the same files; two Work Items on the same repo; two deploys to one environment | Planner assigns file/module ownership per task; merge agent + rebase loop; repo‑level work queue; environment **deploy locks** in the orchestrator |
| B7 | **Reroute after deploy.** Reroute marks downstream artifacts stale, but what if they're already deployed? | Reroute after a deployment creates a new Work Item (fix forward) or triggers rollback; never silently changes deployed state |
| B8 | **Review fatigue.** Human approval at every gate for every Work Item (12 gates at the time) will become the bottleneck | Review‑packet quality (short summary first), batching of low‑risk gates, delegation, SLA metrics, and *measured* risk‑based relaxation once eval data supports it |
| B9 | **Failure handling:** model outage, throttling, budget exhausted mid‑stage, agent stuck in loops, partial infra apply | Defined failure states per stage; pause‑and‑notify on budget; loop and stall detection; IaC apply always followed by state reconciliation; documented recovery playbooks |
| B10 | **Monorepos and multi‑repo systems** (microservices across repos, shared libraries, cross‑repo changes) | Project can link multiple repos; Planner tasks carry a repo; coordinated PRs merged together |

### P2: before the Community public beta

| # | Gap | Proposed direction |
|---|---|---|
| B11 | **Database migrations and data changes in the *built* apps:** schema changes, backfills, irreversible changes | ✅ **Designed** in [12 §2](12-solo-migrations-secrets.md): classified migrations, expand then contract, dry run, person approves destructive changes |
| B12 | **Application secrets and config for the built apps** (per environment), separate from factory secrets | ✅ **Designed** in [12 §3](12-solo-migrations-secrets.md): agents write references, never values |
| B13 | **Upgrading the factory in customer accounts:** new versions, schema migrations, in‑flight durable executions, pack version pinning | **Open (P3).** Direction: running executions stay on their published Lambda version ([ADR-0007](../adr/0007-orchestration-lambda-durable-functions.md)), projects pin pack versions, database upgrades have pre‑checks and rollback (N‑1 → N) |
| B14 | **Supportability:** we can't see inside customer accounts | Support bundle export (redacted logs, config, versions), health dashboard, opt‑in diagnostics telemetry |
| B15 | **Existing customer CI/CD:** many already have GitHub Actions, Jenkins, Argo CD | ✅ **Resolved:** integrate, don't replace. Customer CI results feed the gates ([11 §5](11-code-to-build.md)) |
| B16 | **Pricing and metering definition:** what is counted, and how licence checks behave offline or when expired | ⏸ **Deferred to P4** with the commercial model. The Community edition has no licence checks ([ADR-0006](../adr/0006-community-first-fully-open-source.md)) |
| B17 | **Small teams and solo users:** two‑person rules and role separation can't work with one person | ✅ **Designed** in [12 §1](12-solo-migrations-secrets.md): `solo` policy profile, moved to P1 |

### Later

| # | Gap | Note |
|---|---|---|
| B18 | Project types beyond web/API: **mobile** (signing, store submission, device tests), **data/ML** (datasets, training, model registry), **UI/UX** design stage (wireframes, design systems) | New pipeline templates and Agent Packs |
| B19 | Non‑functional requirements: performance, accessibility, i18n, cost targets as first‑class acceptance criteria | Requirements schema + test types |
| B20 | Value metrics for buyers: time saved, lead time, cost per Work Item vs baseline | Needed for sales; built from Observability data |
| B21 | Dogfooding: use the factory to build the factory once P2 works | Best source of eval data and credibility |
| B22 | IP and licence of generated code; attribution; open source licence contamination | Licence scan exists; add policy and customer‑facing statement |

## C. Recommended next steps
1. Fix **A1–A6** (doc cleanup and the agreed but unwritten changes).
2. Write the P0 designs: **B1** local flavor (fold into 04), **B2** onboarding pipeline, **B3** pre‑flight checks, **B4** threat model, **B5** domain model and artifact schemas.
3. Then start the P1 spike: AgentCore Runtime with a coding agent against a sample repo, to validate B3 early.

## D. Resolution of P0 gaps

| # | Resolved in |
|---|---|
| B1 Local flavor | [04 §1–2](04-platform-core.md): `local` flavor added beside `agentcore` |
| B2 Existing codebases | [01 §3a](01-architecture.md): Onboarding pipeline + brownfield mode (also covers part of B15: integrate with existing CI/CD by default) |
| B3 AWS limits in customer accounts | [03 §4](03-aws-deployment-and-distribution.md): installer pre‑flight checks |
| B4 Factory threat model | [06-security-threat-model.md](06-security-threat-model.md) |
| B5 States and artifact schemas | [07-domain-model.md](07-domain-model.md) (also covers B7: reroute after deploy) |

## E. P1 gaps (B6–B10)

Designed in [08-p1-gaps-design.md](08-p1-gaps-design.md): concurrency and conflicts, reroute after deploy, review fatigue, failure handling, monorepos and multi‑repo. Orchestration: [ADR-0007](../adr/0007-orchestration-lambda-durable-functions.md) (Lambda durable functions; replaced ADR-0004 Temporal).

## F. Gaps found later

| # | Gap | Status |
|---|---|---|
| B23 | How automatic sources (trackers, schedules, CVEs, alerts) become Work Items: triage, de‑duplication, limits, confirmation | ✅ Designed in [10-intake-and-triggers.md](10-intake-and-triggers.md) |
| B24 | Any project without a matching Stack Pack | ✅ Generic fallback pack, [09 §6](09-stack-packs.md) |
| B25 | How the four gates on one PR map to human approvals in GitHub; branch, merge and build flow | ✅ Designed in [11-code-to-build.md](11-code-to-build.md) |
| B26 | The Feedback Ledger had a field to be filled in later, so it wasn't truly append‑only; and PostgreSQL was the last always‑on server | ✅ Fixed in [ADR-0009](../adr/0009-dynamodb-records-and-ledger.md) and [07 §5](07-domain-model.md) |
| B27 | Twelve stages meant about eight approvals and many handoffs; the platform had parts the first release doesn't need | ✅ Simplified to four stages, with smaller changes, in [ADR-0010](../adr/0010-four-stages-and-simpler-platform.md) |
| B28 | A person's answer to an escalation didn't go back to the agent; work could go in circles until the attempt limit; agents had no rule for when to ask | ✅ Designed in [01 §4](01-architecture.md) and [07 §2.2](07-domain-model.md). Ideas from [Kiro's software factory article](https://kiro.dev/blog/software-factory-human-attention/) |
| B29 | A "fair scheduler" was mentioned but never designed | ✅ Work queue in [13 §2](13-scaling.md) |
| B30 | GitHub rate limits were not covered, and the CodeBuild default of 1 build at a time was not checked | ✅ [13 §3](13-scaling.md) and pre‑flight checks in [03](03-aws-deployment-and-distribution.md) |
| B31 | The 25 and 100+ agent targets had no test | ✅ Load test in [13 §5](13-scaling.md), one per phase |
