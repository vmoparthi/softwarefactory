# ADR-0001: Host the factory on AWS, sell it on AWS Marketplace, open‑core licensing

- **Status:** Accepted, **partly superseded by [ADR-0006](0006-community-first-fully-open-source.md)** (Community first; no open-core feature split; Marketplace becomes a later commercial option)
- **Date:** 2026-12-19

## Context
The Software Factory will be a product other companies use, not only an internal tool. Customers want their code, data and cloud credentials to stay under their control. We also want broad adoption and community contributions.

## Decision
1. **AWS is the hosting platform for the factory itself** (originally EKS, now Lambda + API Gateway per [ADR-0008](0008-control-plane-lambda-api-gateway.md); originally Aurora PostgreSQL, now DynamoDB per [ADR-0009](0009-dynamodb-records-and-ledger.md); S3, Bedrock, Secrets Manager/KMS, EventBridge).
2. **Distribution:**
   - **Community Edition:** open source, self‑hosted anywhere (Docker Compose, Helm).
   - **Enterprise Edition:** sold on **AWS Marketplace** as a container/Helm product deployed into the **customer's own AWS account**, with licence entitlement and usage metering through Marketplace.
   - **Cloud Edition (SaaS):** later, on our own AWS, through a Marketplace SaaS listing.
3. **Open‑core:** core platform open source (Apache‑2.0 proposed); enterprise governance, identity, compliance and multi‑tenancy features commercial.
4. **Amazon Bedrock** is the default model provider in customer‑deployed editions, so model usage and data stay in the customer's account.
5. The factory still **deploys built projects to any cloud** through Cloud Packs.

## Consequences
- ✅ Strong enterprise story: data residency, customer‑controlled IAM, billing through existing AWS commitments.
- ✅ Open source drives adoption and pack ecosystem growth.
- ⚠️ Must keep the Helm chart portable (no hard AWS‑only dependencies in Community) while the AWS reference deployment is first‑class.
- ⚠️ Need a licence‑key / entitlement mechanism and a clean open source / enterprise code boundary from P2.
- ⚠️ Marketplace listing requirements (image scanning, metering integration, docs) become release criteria.

## Alternatives considered
- **SaaS only:** simpler to operate, but harder to sell to regulated enterprises that require data to stay in their account.
- **Fully proprietary:** more control, but slower adoption and no ecosystem.
- **Multi‑cloud hosting from day one:** wider market, but triples operations and listing effort. Deferred.
