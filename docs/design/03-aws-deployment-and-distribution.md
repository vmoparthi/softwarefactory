# Software Factory — AWS Deployment & Distribution (v0.2 draft)

> Decisions: [ADR-0001](../adr/0001-aws-hosting-marketplace-open-core.md), **updated by [ADR-0006](../adr/0006-community-first-fully-open-source.md)** (Community first, fully open source, AgentCore on AWS) and [ADR-0005](../adr/0005-python-core-language.md) (Python). Related: [01](01-architecture.md), [02](02-platform-capabilities.md), [04](04-platform-core.md).

## 1. Decisions in one paragraph

The first release is the **open source Community edition**, which users install into **their own AWS account**. It uses **AgentCore** for runtime, memory, tool gateway, identity and observability, plus Lambda, API Gateway, DynamoDB, S3, Bedrock and EventBridge. **Enterprise‑grade features are open source too**: SSO, multi‑tenancy, guardrails and compliance. A non‑AWS flavor is paused ([ADR-0010](../adr/0010-four-stages-and-simpler-platform.md)). Projects the factory *builds* can still deploy to **any cloud** through Cloud Packs. The commercial model (Marketplace listing with support, SaaS, support contracts) is decided later.

---

## 2. Edition

| | **Community** (open source, first) | Commercial offerings (later, to decide) |
|---|---|---|
| **Available from** | Public beta **P2**, 1.0 **P3** | P4 at the earliest |
| Who runs it | The user, in their own AWS account (`agentcore` flavor); laptops (`local`) | Options: us (SaaS), or the user with paid support |
| Install | CloudFormation quick‑start or `cdk deploy` on AWS (with pre‑flight checks); `docker compose` for `local` | Possibly an AWS Marketplace listing of the same software |
| Licence | **Apache‑2.0** (decided) | Same software; paid service, support or hosting |
| Full four‑stage pipeline, three‑layer gates, gate modes | ✅ | — |
| Agent runtime, MCP tools, Pack SDK, Stack & Cloud Packs | ✅ | — |
| API, CLI, Console, GitHub integration | ✅ | — |
| **SSO (SAML/OIDC), SCIM, RBAC/ABAC** | ✅ | — |
| **Multi‑tenancy**: orgs, workspaces, quotas, isolation, chargeback reports | ✅ | — |
| **Guardrails**: org policies lower levels can't weaken, waivers, risk scoring | ✅ | — |
| **Compliance**: Policy Packs (e.g. SOC 2, HIPAA baselines), evidence export | ✅ | — |
| HA / multi‑AZ reference deployment, DR runbooks | ✅ (docs + templates) | Managed or supported |
| Priority support, SLA, certified partner packs | Community support | Commercial |

There is **no feature split**: one codebase, no licence keys, no `ee/` directory.

---

## 3. Model costs and the commercial model (later)

**Model costs:** LLM usage runs through **Amazon Bedrock in the user's own account**, so the user pays AWS directly for tokens and their data never leaves their account.

**Commercial options to decide after Community traction:**
| Option | Notes |
|---|---|
| AWS Marketplace listing (container product of the same software) with support/SLA | Uses customers' AWS commitments; the earlier listing design still applies: CloudFormation (the Helm part no longer applies, [ADR-0008](../adr/0008-control-plane-lambda-api-gateway.md)), License Manager / Metering for paid tiers |
| Managed SaaS on our AWS | Marketplace SaaS listing possible |
| Support and services contracts | No product changes needed |
| Certified / partner pack programme | Builds the ecosystem |

---

## 4. Reference deployment in the customer's AWS account

![Software Factory on AWS: a request enters through GitHub or the Console, a Lambda durable function runs four stages (Define, Design, Build, Ship), and each stage does the work, passes a gate and ships](../diagrams/aws-architecture.svg)

The [README](../../README.md#architecture) explains each number. Editable source: [aws-architecture.drawio](../diagrams/aws-architecture.drawio) (open it in [draw.io](https://app.diagrams.net)). To keep it readable, the diagram leaves out WAF, networking and the feedback loop into Evals.

**Not on AWS:** there is no EKS cluster and no Helm chart ([ADR-0008](../adr/0008-control-plane-lambda-api-gateway.md)).

### AWS service choices

| Need | AWS service | Notes |
|---|---|---|
| API and webhooks | **Lambda** behind **API Gateway** (REST). The Console refreshes every few seconds | [ADR-0008](../adr/0008-control-plane-lambda-api-gateway.md). Fargate is the fallback |
| Console | Static files on **S3 + CloudFront** | |
| Deploy runners | **CodeBuild** projects, one per runner pool | Each has its own IAM role |
| Agent sandboxes | **AgentCore Runtime** sessions (P1+) | See §5 and [04 §3.2](04-platform-core.md) |
| Database | **DynamoDB**, on‑demand: `sf-core`, `sf-ledger`, `sf-locks` ([ADR-0009](../adr/0009-dynamodb-records-and-ledger.md)) | Records, Feedback Ledger and locks. Reports use exports to S3 with **Athena** |
| Workflows | **Lambda durable functions** (orchestrator) + plain **Lambda** for short jobs | Serverless; no charge while waiting for approvals ([ADR-0007](../adr/0007-orchestration-lambda-durable-functions.md)) |
| Artifacts | **S3** (with versioning and Object Lock for audit) | |
| Images | **ECR** | Factory images and Stack Pack sandbox images |
| Secrets | **Secrets Manager + KMS** | Customer‑managed keys supported |
| LLMs | **Any model in Amazon Bedrock** ([ADR-0011](../adr/0011-any-model-through-bedrock.md)) | Data stays in the customer's account |
| Events | **EventBridge** | Customers subscribe with their own rules |
| Identity | Customer IdP via SAML/OIDC; **Cognito** for small installs | |
| Edge | **AWS WAF** on API Gateway and CloudFront; optional private API endpoint | |
| Observability | **CloudWatch** + OpenTelemetry collector (export to Datadog/Grafana optional) | |
| Infra as code for the factory itself | **AWS CDK in Python**. The CloudFormation quick‑start is made from it | [ADR-0013](../adr/0013-deploy-with-aws-cdk.md). Terraform only if users ask |

### Sizing profiles (initial targets, to validate)
These are tested by the load test in [13 §5](13-scaling.md).

| Profile | For | Shape |
|---|---|---|
| **Starter** | One team, evaluation | On‑demand DynamoDB, no VPC for the control plane, 5 concurrent agent runs |
| **Standard** | Several teams | On‑demand DynamoDB, 25 concurrent runs |
| **Large** | Many teams, compliance | DynamoDB with optional global tables for DR, separate deploy runner pools per business unit, PrivateLink, customer KMS keys, 100+ concurrent runs |

---

### Installer pre‑flight checks (gap B3)
A fresh install must not fail or throttle on day one because of account limits. The CloudFormation quick‑start runs a **pre‑flight check** (also available as `sf doctor aws`) before creating anything, and again after install:

| Check | Pass condition | If it fails |
|---|---|---|
| **Region** | AgentCore Runtime, Memory, Gateway and Identity are available in the chosen region | Offer supported regions; or per‑pillar fallback to another provider (e.g. our own memory service) |
| **Bedrock model access** | The chosen models are enabled in the account and region | Link to enable model access; block install until done |
| **Bedrock quotas** | Tokens‑per‑minute and requests‑per‑minute meet the sizing profile | Show the gap; generate the Service Quotas increase requests; install in reduced‑concurrency mode until approved |
| **Cross‑region inference vs data residency** | If the org requires data to stay in‑region, cross‑region inference profiles are disabled | Use in‑region model IDs only; warn about lower throughput |
| **AgentCore quotas** | Concurrent Runtime sessions and other limits meet the sizing profile | Same as Bedrock quotas |
| **CodeBuild quota** | Concurrent builds meet the sizing profile. The default is **1** per environment size | Generate the quota increase request; install with a smaller `builds` pool until approved ([13](13-scaling.md)) |
| **Lambda quota** | Concurrent executions meet the sizing profile (new accounts start lower) | Generate the quota increase request |
| **Runtime image limits** | Stack Pack runtime images fit AgentCore image size limits | Slim the image or route heavy steps to CodeBuild |
| **Networking** | VPC endpoints (or NAT egress) reach Bedrock, AgentCore, ECR, S3, git host | Generate the missing endpoint resources |
| **IAM** | The installer role can create the listed resources; no SCP blocks them | Print the exact denied actions |
| **DynamoDB** | Table and throughput quotas meet the sizing profile; point‑in‑time recovery is on | Generate the quota requests |

Results are shown in the Console's **Health** page and included in support bundles. Limits and quotas are read live from AWS, never hard‑coded, because they change.

---

## 5. Where agents run (execution plane on AWS)

Each agent run is its own **AgentCore Runtime session** ([04 §3.2](04-platform-core.md)):

1. The orchestrator starts a session from the Stack Pack image in ECR.
2. The agent loop runs **inside the session**. Reasoning calls go to **Bedrock**. Remote tools go through **AgentCore Gateway**.
3. Guardrails: egress allow‑list, a role for that run only, and token, time and cost limits.
4. Outputs go to Git and S3, and the trace goes to CloudWatch. Then the session ends.

Steps that need cloud access or heavy builds run in **CodeBuild**, one project per **runner pool**.

**Runner pools** are set per step in the pipeline YAML:
```yaml
stages:
  build:
    default:        { runner_pool: default }
  ship:
    infrastructure: { runner_pool: deploy-nonprod }
    deploy.staging: { runner_pool: deploy-nonprod }
    deploy.prod:    { runner_pool: deploy-prod }   # only pool allowed to assume prod roles
```
- **Pools in the factory account** handle Define, Design and Build.
- **Remote pools** run in other AWS accounts or VPCs (or in GCP/Azure/on‑prem Kubernetes). They connect **outbound only** to the factory. Use them when deploy credentials or private networks must stay in a separate account.

**Deploying to targets:**
- **AWS:** cross‑account IAM roles, assumable only by the matching pool and only after the gate approves.
- **GCP / Azure:** OIDC workload identity federation; no stored keys.
- **Kubernetes:** scoped service accounts or GitOps (Argo CD/Flux) pull.

---

## 6. Open source project setup

| Item | Proposal |
|---|---|
| Licence | **Apache‑2.0** for everything (decided). No `ee/` directory, no licence keys |
| Repo | Public GitHub monorepo (Python, uv workspaces; layout in 01 §10); packs in separate repos for independent release cycles |
| Governance | Maintainers file, CONTRIBUTING, DCO, code of conduct, public roadmap, security policy (private vulnerability reporting) |
| Releases | Semantic versioning; signed images (cosign) on ECR Public / GHCR; PyPI packages for `sf` CLI and SDKs |
| Installs | **AWS:** CloudFormation quick‑start or `cdk deploy` (`agentcore` flavor). **Laptop:** `docker compose up` (`local` flavor). |
| Model access | Any model in Bedrock; other providers can be added behind `ModelProvider` ([ADR-0011](../adr/0011-any-model-through-bedrock.md)) |
| Telemetry | None by default; optional anonymous usage stats with explicit opt‑in |

---

## 7. Impact on the roadmap

See the single roadmap: [roadmap.md](roadmap.md).

## 8. Open decisions
1. ~~**Licence**~~ → **Decided:** Apache‑2.0 (most adoption; cloud vendors may host it commercially, accepted).
2. **Commercial model** (after Community traction): Marketplace listing with support, SaaS, support contracts.
3. ~~**Temporal**~~ → **Decided:** Lambda durable functions ([ADR-0007](../adr/0007-orchestration-lambda-durable-functions.md)).
4. ~~**Control plane compute**~~ → **Decided:** Lambda + API Gateway, Console on S3 + CloudFront ([ADR-0008](../adr/0008-control-plane-lambda-api-gateway.md)).
