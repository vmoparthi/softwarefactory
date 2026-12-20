# Software Factory — AWS Deployment & Distribution (v0.2 draft)

> Decisions: [ADR-0001](../adr/0001-aws-hosting-marketplace-open-core.md), **updated by [ADR-0006](../adr/0006-community-first-fully-open-source.md)** (Community first, fully open source, AgentCore on AWS) and [ADR-0005](../adr/0005-python-core-language.md) (Python). Related: [01](01-architecture.md), [02](02-platform-capabilities.md), [04](04-platform-core.md).

## 1. Decisions in one paragraph

The first release is the **open source Community edition**, which users install into **their own AWS account**. It uses **AgentCore** for runtime, memory, tool gateway, identity and observability, plus EKS, PostgreSQL, S3, S3 Vectors, Bedrock and EventBridge. **Enterprise‑grade features are open source too**: SSO, multi‑tenancy, guardrails and compliance. A non‑AWS `oss` flavor comes later for portability. Projects the factory *builds* can still deploy to **any cloud** through Cloud Packs. The commercial model (Marketplace listing with support, SaaS, support contracts) is decided later.

---

## 2. Edition

| | **Community** (open source, first) | Commercial offerings (later, to decide) |
|---|---|---|
| **Available from** | Public beta **P2**, 1.0 **P3** | P4 at the earliest |
| Who runs it | The user, in their own AWS account (`agentcore` flavor); laptops (`local`); other platforms later (`oss`) | Options: us (SaaS), or the user with paid support |
| Install | CloudFormation quick‑start or Terraform module on AWS (with pre‑flight checks); `docker compose` for `local` | Possibly an AWS Marketplace listing of the same software |
| Licence | **Apache‑2.0** (decided) | Same software; paid service, support or hosting |
| Full 12‑stage pipeline, three‑layer gates, gate modes | ✅ | — |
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

**Model costs:** LLM usage runs through **Amazon Bedrock in the user's own account**, so the user pays AWS directly for tokens and their data never leaves their account. A direct Anthropic API key remains an option.

**Commercial options to decide after Community traction:**
| Option | Notes |
|---|---|
| AWS Marketplace listing (container product of the same software) with support/SLA | Uses customers' AWS commitments; the earlier listing design still applies: Helm on EKS + CloudFormation, License Manager / Metering for paid tiers |
| Managed SaaS on our AWS | Marketplace SaaS listing possible |
| Support and services contracts | No product changes needed |
| Certified / partner pack programme | Builds the ecosystem |

---

## 4. Reference deployment in the customer's AWS account

```mermaid
flowchart TB
  subgraph CustAcct[User AWS account - factory account]
    subgraph VPC[VPC - 3 AZs]
      ALB[ALB + AWS WAF] --> API
      subgraph EKS[Amazon EKS]
        subgraph CP[Control plane node group]
          API[Factory API]
          Console[Console]
          Orch[Factory API workers]
          Gate[Gate engine + OPA]
        end
        subgraph RP[Runner pool - isolated nodes]
          Runner[Agent runners]
          SB[Sandboxes - one per agent run]
        end
      end
      Aurora[(PostgreSQL - RDS or Aurora - factory records)]
      LDF[Lambda durable functions - orchestrator]
    end
    S3[(S3 - artifacts, logs, review packets)]
    ECR[(ECR - factory + sandbox images)]
    SM[Secrets Manager + KMS]
    Bedrock[Amazon Bedrock - Claude models]
    CW[CloudWatch / OpenTelemetry]
    EB[EventBridge - platform events]
  end

  subgraph Targets[Deployment targets]
    AWST[Other AWS accounts - cross-account IAM roles]
    GCP[GCP - workload identity federation]
    AZ[Azure - federated credentials]
    K8s[Any Kubernetes]
  end

  IdP[Customer IdP - Okta / Entra / Cognito] --> ALB
  GH[GitHub / GitLab] <--> API
  Runner --> Bedrock
  Runner --> S3
  Runner --> SM
  Orch --> Aurora
  SB -->|short-lived creds| Targets
```

### AWS service choices

| Need | AWS service | Notes |
|---|---|---|
| Compute (control plane) | **Amazon EKS** | Portable: the same Helm chart serves Community users on any Kubernetes |
| Agent sandboxes | **AgentCore Runtime** sessions (AgentCore flavor, P1+). The EKS node group with gVisor/Kata (or EKS on Fargate) is the `oss` flavor (P3) | See §5 and [04 §3.2](04-platform-core.md) |
| Database | **One PostgreSQL 15+** ([ADR-0003](../adr/0003-single-postgres-database.md)): RDS PostgreSQL (Starter), Aurora PostgreSQL (Standard/Enterprise), or the customer's own | Factory records, Feedback Ledger. Code uses standard Postgres only |
| Workflows | **Lambda durable functions** (orchestrator) + plain **Lambda** for short jobs | Serverless; no charge while waiting for approvals ([ADR-0007](../adr/0007-orchestration-lambda-durable-functions.md)) |
| Artifacts | **S3** (with versioning and Object Lock for audit) | |
| Images | **ECR** | Factory images and Stack Pack sandbox images |
| Secrets | **Secrets Manager + KMS** | Customer‑managed keys supported |
| LLMs | **Amazon Bedrock** (Claude) by default; Anthropic API optional | Data stays in the customer's account |
| Events | **EventBridge** | Customers subscribe with their own rules |
| Identity | Customer IdP via SAML/OIDC; **Cognito** for small installs | |
| Edge | **ALB + WAF**, optionally private‑only via PrivateLink | |
| Observability | **CloudWatch** + OpenTelemetry collector (export to Datadog/Grafana optional) | |
| Infra as code for the factory itself | **CloudFormation** quick‑start and **Terraform** module (both open source) | |

### Sizing profiles (initial targets, to validate)
| Profile | For | Shape |
|---|---|---|
| **Starter** | One team, evaluation | Single‑AZ, small EKS (2–3 nodes), **RDS PostgreSQL single instance**, 5 concurrent agent runs |
| **Standard** | Several teams | Multi‑AZ, **Aurora PostgreSQL Serverless v2**, 25 concurrent runs |
| **Large** | Many teams, compliance | Multi‑AZ, **Aurora PostgreSQL provisioned** (Global Database optional), separate deploy runner pools per business unit, PrivateLink, customer KMS keys, 100+ concurrent runs |
| **Bring your own DB** | Customers with a Postgres standard | Any reachable PostgreSQL 15+ endpoint |

---

### Installer pre‑flight checks (gap B3)
A fresh install must not fail or throttle on day one because of account limits. The CloudFormation quick‑start runs a **pre‑flight check** (also available as `sf doctor aws`) before creating anything, and again after install:

| Check | Pass condition | If it fails |
|---|---|---|
| **Region** | AgentCore Runtime, Memory, Gateway and Identity are available in the chosen region | Offer supported regions; or per‑pillar fallback to `oss` providers (e.g. k8s runtime, Postgres memory) |
| **Bedrock model access** | Required Claude models are enabled in the account and region | Link to enable model access; block install until done |
| **Bedrock quotas** | Tokens‑per‑minute and requests‑per‑minute meet the sizing profile | Show the gap; generate the Service Quotas increase requests; install in reduced‑concurrency mode until approved |
| **Cross‑region inference vs data residency** | If the org requires data to stay in‑region, cross‑region inference profiles are disabled | Use in‑region model IDs only; warn about lower throughput |
| **AgentCore quotas** | Concurrent Runtime sessions and other limits meet the sizing profile | Same as Bedrock quotas |
| **Runtime image limits** | Stack Pack runtime images fit AgentCore image size limits | Slim the image or route heavy steps to CodeBuild |
| **Networking** | VPC endpoints (or NAT egress) reach Bedrock, AgentCore, ECR, S3, git host | Generate the missing endpoint resources |
| **IAM** | The installer role can create the listed resources; no SCP blocks them | Print the exact denied actions |
| **Database** | Postgres 15+ reachable, required extensions available | Suggest RDS/Aurora settings |

Results are shown in the Console's **Health** page and included in support bundles. Limits and quotas are read live from AWS, never hard‑coded, because they change.

---

## 5. Where agents run (execution plane on AWS)

> In the AgentCore flavor, each agent run is an **AgentCore Runtime session** (see 04 §3.2); steps 2–5 below describe the **open source flavor** on EKS. Runner pools for deploy stages still apply in both flavors.

1. The orchestrator queues an `AgentRun` task (in the `oss` flavor, on that flavor's orchestrator queue).
2. A runner in the **runner pool** picks it up and starts a **fresh sandbox pod** from the Stack Pack image in ECR.
3. The agent loop (Claude Agent SDK) runs **inside the sandbox**. Reasoning calls go to **Bedrock**; tool calls (MCP) run in the sandbox.
4. Guardrails:
   - Kubernetes NetworkPolicy plus egress allow‑list (git host, package registries, Bedrock endpoint)
   - IRSA / EKS Pod Identity giving each sandbox a narrowly scoped role for that run only
   - token, time and cost limits.
5. Outputs go to git and S3, the trace goes to CloudWatch/S3, and **the pod is deleted**.

**Runner pools** are defined per stage in the pipeline YAML:
```yaml
stages:
  implementation: { runner_pool: default }
  infra:          { runner_pool: deploy-nonprod }
  deploy.prod:    { runner_pool: deploy-prod }   # only pool allowed to assume prod roles
```
- **Pools in the factory account** handle requirements, design, code, test and review.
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
| Releases | Semantic versioning; signed images (cosign) on ECR Public / GHCR; Helm chart repo; PyPI packages for `sf` CLI and SDKs |
| Installs | **AWS:** CloudFormation quick‑start or Terraform module (`agentcore` flavor). **Laptop:** `docker compose up` (`local` flavor). **Other platforms:** Helm with the `oss` flavor (later) |
| Model access | Bedrock by default; Anthropic API or other providers via the Model Gateway |
| Telemetry | None by default; optional anonymous usage stats with explicit opt‑in |

---

## 7. Impact on the roadmap

See the single roadmap: [roadmap.md](roadmap.md).

## 8. Open decisions
1. ~~**Licence**~~ → **Decided:** Apache‑2.0 (most adoption; cloud vendors may host it commercially, accepted).
2. **Commercial model** (after Community traction): Marketplace listing with support, SaaS, support contracts.
3. ~~**Temporal**~~ → **Decided:** Lambda durable functions ([ADR-0007](../adr/0007-orchestration-lambda-durable-functions.md)).
4. **Control plane compute:** with Temporal gone, EKS mainly hosts the API and Console. Move to Lambda + API Gateway or ECS Fargate? (separate ADR)
