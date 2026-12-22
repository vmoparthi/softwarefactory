# ADR-0006: Community edition first, fully open source, deployed on AWS with AgentCore

- **Status:** Accepted, **updated by [ADR-0010](0010-four-stages-and-simpler-platform.md)** (`oss` flavor paused, S3 Vectors postponed)
- **Date:** 2026-12-19
- **Supersedes in part:** [ADR-0001](0001-aws-hosting-marketplace-open-core.md) (open‑core split; Enterprise on Marketplace first), [ADR-0002](0002-agentcore-first-provider-flavors.md) (AgentCore flavor tied to Enterprise; open source flavor second)

## Context
ADR‑0001 planned an open‑core model: a limited open source Community edition, plus an Enterprise edition on AWS Marketplace with SSO, multi‑tenancy, guardrails and compliance. The direction has changed: **build the open source Community edition first, deploy it on AWS, and include the enterprise‑grade features in it.**

## Decision
1. **Community edition first.** It is the first thing released.
2. **Fully open source.** SSO (SAML/OIDC) and SCIM, **multi‑tenancy**, **guardrails** (org policies that lower levels cannot weaken, waivers, risk scoring) and **compliance** (Policy Packs, evidence export) are all in the open source edition. There is no `ee/` directory and no licence key.
3. **AWS is the reference deployment**, installed into the user's own AWS account (CloudFormation quick‑start or Terraform module; now [CDK](0013-deploy-with-aws-cdk.md)), with **AgentCore as the default providers** (Runtime, Memory, Gateway, Identity, Observability) plus Lambda and API Gateway ([ADR-0008](0008-control-plane-lambda-api-gateway.md)), DynamoDB ([ADR-0009](0009-dynamodb-records-and-ledger.md)), S3, S3 Vectors, Bedrock and EventBridge.
4. **Flavors:**
   - `agentcore`: the default Community deployment on AWS (P1+)
   - `local`: laptops, CI and contributors (P1+)
   - `oss`: **non‑AWS** portability (any Kubernetes, other clouds, on‑prem) for the same open source edition (later)
5. The provider‑interface rule from ADR‑0002 stays: **no agent or Pack calls AWS directly**, so the `oss` flavor remains a provider swap.
6. Licence: **Apache‑2.0** (confirmed 2026‑12‑19).
7. **Commercial model is open** and comes after Community traction. Options: an AWS Marketplace listing of the same software with support and SLA, a managed SaaS, paid support contracts, certified packs.
8. Unchanged from ADR‑0001: the factory runs on AWS; built apps can deploy to **any cloud**; Bedrock is the default model provider.

## Consequences
- ✅ Fastest path to users and contributors; one edition to build and test.
- ✅ Enterprise‑grade features attract larger organisations early.
- ⚠️ Community on AWS depends on AWS‑only services (AgentCore) until the `oss` flavor ships; portability claims must be honest about that.
- ⚠️ No built‑in revenue from features; monetisation must come from service, hosting or support.
- ⚠️ Multi‑tenancy, SSO and compliance move earlier in the roadmap, so the scope of P2–P3 grows.
- ⚠️ With Apache‑2.0, cloud vendors can host it commercially. Accepted: adoption matters more.
