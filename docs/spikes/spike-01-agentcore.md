# Spike 01: Can AgentCore run the factory's coding agents?

- **Status:** Planned
- **Timebox:** 5 working days
- **Region:** us-east-1
- **Budget cap:** USD 500, enforced with an AWS Budget alert (expected spend is much lower; see §7)
- **Related:** [04 Platform Core](../design/04-platform-core.md) · [03 pre‑flight checks](../design/03-aws-deployment-and-distribution.md) · [05 gap B3](../design/05-design-review.md) · [06 threat model](../design/06-security-threat-model.md) · [roadmap P1](../design/roadmap.md)

## 1. Why this spike
The whole P1–P3 plan assumes Amazon Bedrock AgentCore can run long, tool‑heavy **coding** agents safely and affordably. If that assumption is wrong, we want to know in week 1, not month 3. The spike answers specific questions with measurements and ends in a **go / adjust / no‑go** decision.

Spike code is throwaway. It lives in `spikes/agentcore/` and is never imported by product code.

## 2. What the AWS docs already say (checked 2026‑12‑19)
Sources: AgentCore quotas page, AgentCore pricing page, S3 Vectors limitations page, S3 pricing page. Numbers can change; the spike re‑checks them in our account.

| Area | Documented value | What it means for us |
|---|---|---|
| Runtime session length | Up to **8 hours** (microVMs); configurable | Enough for most stage runs; longer work splits across sessions (design already assumes this) |
| Idle timeout | **15 min** default, configurable up to 8 h | Agents waiting on slow tools must keep the session active, or we raise it |
| Sync request timeout | **15 min**; streaming up to 60 min | Long agent runs must use **async invocation** |
| Async jobs | Up to **8 hours** (microVMs) | Matches our "start async, resume by callback" design |
| Container image | **2 GB** (platform V1) / **10 GB** (V2), compressed | Stack Pack runtime images must stay under this; V2 gives room |
| CPU / memory | **2 vCPU / 8 GB** default, up to **8 vCPU / 32 GB** (V2) | Enough for lint/type‑check/test of typical services |
| Payload | 100 MB | Fine |
| Concurrent sessions | **5,000** per account in us-east-1 (adjustable) | Far above our needs |
| Architectures | arm and x86 both priced | Prefer arm (cheaper) if our tools run there |
| Gateway | 100 targets/gateway, 1,000 tools/target, 15 min invocation timeout, 2,000 TPS | Fine; long tools (builds) must be async |
| Memory | 150 memory resources/account/region; events up to 10 MB; expiry 7–365 days | One resource per tenant won't scale past 150 tenants: **must test namespaces instead** |
| Identity | 11,000 workload identities; 50 OAuth providers | Fine |
| Code Interpreter / Browser | 1,000 concurrent sessions; 10 GB disk | Fine |
| Policy (Cedar) | 1,000 engines, 1,000 policies/engine, 10 KB/policy | Fine |
| S3 Vectors | up to 2 billion vectors/index, 1–4,096 dims, top‑k up to 10,000, metadata filters | Fine; **query latency not documented: must measure** |
| **Not found in the docs** | Whether **VPC mode / egress restriction** applies to microVM sessions; preview vs GA status of Policy and Evaluations; region list | **Must verify in the spike** |

## 3. Questions the spike must answer

| # | Question | Pass condition |
|---|---|---|
| Q1 | Can a Python Claude Agent SDK coding agent, in a container built from our Stack Pack runtime image, run in AgentCore Runtime? | Deploys and runs; image < 2 GB (or V2 confirmed) |
| Q2 | Can it complete a real coding task end to end (clone, edit, `uv`/`ruff`/`pyright`/`pytest`, commit, open a PR)? | ≥ 4 of 5 runs succeed on the sample tasks |
| Q3 | Do long runs work (> 15 min) via async invocation, and can a run resume from a git checkpoint after the session dies? | 45‑min run completes; killed run resumes from last commit |
| Q4 | **Can we restrict network egress** to an allow‑list (git host, package mirror, Bedrock, Gateway)? | Disallowed host unreachable; allowed hosts work |
| Q5 | Are sessions isolated (no shared filesystem/credentials between runs)? | Second session sees nothing from the first |
| Q6 | Can tool calls go through **AgentCore Gateway** with a **Cedar** policy that actually blocks a forbidden action? | "Push to `main`" denied; "push to `wi/*`" allowed; decision logged |
| Q7 | Can **AgentCore Identity** hold the GitHub token so the agent never sees it? | Token absent from session env, files and traces; PR still created |
| Q8 | Does **AgentCore Memory** keep two tenants apart using namespaces in one memory resource? | Tenant A cannot retrieve tenant B's records |
| Q9 | Is **S3 Vectors** fast enough for code retrieval? | p95 query latency ≤ 300 ms at top‑k 20 with a tenant/project metadata filter |
| Q10 | Can we attribute cost per agent run (runtime + model tokens)? | Cost per run reported within ±10% of the bill |
| Q11 | What are the **Bedrock** quotas and model access in a fresh account for the Claude models we route to? | Known numbers; quota requests filed if too low for 10 concurrent runs |
| Q12 | Can heavy builds (container image) be handed to **CodeBuild** as a tool? | Image built and pushed to ECR from an agent tool call |
| Q13 | Do **Lambda durable functions** work as our orchestrator in us-east-1 ([ADR-0007](../adr/0007-orchestration-lambda-durable-functions.md))? Callback waits of several days, resume from a GitHub review webhook, map fan‑out, version pinning for in‑flight runs | A callback waits ≥ 3 days and resumes; a deploy of new code doesn't break a running execution; ops/storage per Work Item well under 30,000 / 100 MB |
| Q14 | Is **AgentCore Evaluations** (offline and online) available and usable for our evals? | One custom evaluator scores 20 recorded agent runs; one online config scores live runs |

## 4. Setup (day 1 morning)
- **AWS account:** a separate sandbox account (not production), us-east-1, with an AWS Budget alert at USD 200 and USD 500.
- **Model access:** enable the Claude models on Bedrock; record default quotas (Q11).
- **GitHub:** a throwaway sample repo `sf-spike-sample` (small FastAPI service with tests), plus a GitHub App or fine‑grained token scoped to that repo only.
- **Local:** Python 3.12, uv, Docker (arm64 builds), AWS CLI, the AgentCore Python SDK / starter toolkit.
- **No servers or database cluster needed:** orchestration in the spike is a small Lambda durable function (or a Python script).

## 5. Experiments and day plan

| Day | Experiment | Answers |
|---|---|---|
| **1** | **E1 Hello agent:** build the runtime image (factory base + `stack-python-fastapi` tools), deploy to AgentCore Runtime (arm64), invoke a trivial task. Record image size, cold start, warm start | Q1 |
| 1 | **E2 Bedrock quotas:** record model access and TPM/RPM quotas; file increases if needed | Q11 |
| **2** | **E3 Coding task:** 5 tasks on the sample repo (add endpoint, fix failing test, add validation, refactor module, add migration). Agent clones, edits, runs `uv sync`, `ruff`, `pyright`, `pytest`, commits, opens PR. Record success, duration, tokens, cost | Q2, Q10 |
| 2 | **E4 Isolation:** run two sessions back to back; look for leftover files, env vars, credentials | Q5 |
| **3** | **E5 Egress control:** try VPC mode / network configuration; attempt allowed and disallowed hosts. If not possible, document the gap and the fallback | Q4 |
| 3 | **E6 Gateway + Cedar:** expose `git_push` and `create_pr` tools through AgentCore Gateway; add a Cedar policy denying pushes to `main`; verify allow/deny and logging | Q6 |
| 3 | **E7 Identity:** store the GitHub credential in AgentCore Identity; tools use it; scan session env, filesystem and traces for the token | Q7 |
| **4** | **E8 Long runs:** async invocation of a 45‑min task with heartbeats; kill the session mid‑run and resume from the last git checkpoint driven by a Lambda durable function that waits on a callback | Q3, Q13 |
| 4 | **E9 Memory:** one memory resource, two tenant namespaces; write events, run long‑term extraction, try cross‑tenant retrieval | Q8 |
| 4 | **E10 S3 Vectors:** embed the sample repo plus a larger open source repo (~50k chunks) with a Bedrock embedding model; measure p50/p95 query latency with metadata filters | Q9 |
| **5** | **E11 CodeBuild tool:** agent triggers an image build via a Gateway tool; result pushed to ECR | Q12 |
| 5 | **E12 Cost attribution:** compare per‑run cost from our tags/logs with Cost Explorer for the spike days | Q10 |
| 5 | **Write‑up:** spike report, update docs and ADRs, go / adjust / no‑go | — |

## 6. Decision rules
| Result | Decision |
|---|---|
| Q1, Q2, Q3, Q5, Q6, Q7 pass | **Go** with AgentCore as the default runtime/gateway/identity providers |
| Q4 (egress control) fails | **Adjust:** run agent sessions behind our own egress proxy, or use AgentCore Runtime "Instances" in our VPC; re‑assess threat T1/T3 |
| Q6 fails (Gateway policy not usable) | **Adjust:** keep AgentCore Gateway for routing but enforce Cedar in our own gateway layer |
| Q8 fails | **Adjust:** use our own memory provider (DynamoDB) for tenant isolation; AgentCore Memory only for run‑scope memory |
| Q9 fails | **Adjust:** use OpenSearch Serverless for retrieval; S3 Vectors for cold/large indexes |
| Q2 or Q3 fail badly (< 3/5 tasks, no resume) | **No‑go for Runtime:** use the EKS sandbox runtime (`oss` provider) on AWS from P1; keep other AgentCore services if they passed |

## 7. Cost estimate
Based on the published us-east-1 prices (§2) and these assumptions: ~60 agent runs in total, average 20 minutes each, 2 vCPU / 8 GB, CPU busy about 40% of the time (the rest is waiting on the model, which AgentCore does not bill as CPU).

| Item | Estimate |
|---|---|
| AgentCore Runtime (arm: $0.1276/vCPU‑h, $0.0169/GB‑h) | ~**$5** (CPU ≈ 60 × 0.33 h × 2 vCPU × 40% × $0.1276 ≈ $2; memory ≈ 60 × 0.33 h × 8 GB × $0.0169 ≈ $3) |
| Gateway, Identity, Policy calls | < **$1** |
| Memory (events + long‑term records) | < **$5** |
| Code Interpreter / Browser (light use) | < **$2** |
| S3 Vectors (~50k vectors, a few thousand queries) | < **$2** |
| CodeBuild (a handful of image builds) | < **$5** |
| ECR, S3, CloudWatch | < **$10** |
| **Bedrock model tokens** (the main cost; depends on model and prompt caching) | **$100–$350** (assumes roughly $2–$6 per coding run across ~60 runs; measured exactly in E3/E12) |
| **Total** | **~$125–$380**, under the $500 cap |

Model token prices are not quoted here because they depend on the Claude model chosen on Bedrock; E2/E3 record the real figures.

## 8. Deliverables
1. `docs/spikes/spike-01-agentcore-report.md`: measurements for Q1–Q12, costs, screenshots or logs, and the decision.
2. Updated docs: limits and decisions in [04](../design/04-platform-core.md), pre‑flight values in [03](../design/03-aws-deployment-and-distribution.md), mitigations in [06](../design/06-security-threat-model.md), and a new ADR if any provider changes.
3. `spikes/agentcore/`: throwaway code (runtime Dockerfile, agent entrypoint, Gateway/Cedar config, scripts), kept for reference.
4. A first draft of the **runtime base image** and **`stack-python-fastapi` runtime image**, which P1 reuses.

## 9. What's needed from you before day 1
- A sandbox AWS account in us-east-1 with admin access for the spike, and the Budget alerts set.
- Claude model access enabled in Bedrock (console step that needs your approval).
- A throwaway GitHub repo and a fine‑grained token or GitHub App scoped to it only.
- Decide who runs it: you, or me working in this session with AWS credentials you configure locally (I never handle the credentials themselves; the AWS CLI reads them from your profile).
