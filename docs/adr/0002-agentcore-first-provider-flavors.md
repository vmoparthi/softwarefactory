# ADR-0002: Build the Platform Core on Amazon Bedrock AgentCore first, open source providers second

- **Status:** Accepted, **updated by [ADR-0006](0006-community-first-fully-open-source.md)** (AgentCore flavor is now the default for the open source Community edition on AWS; `oss` flavor is for non-AWS portability) and by [ADR-0010](0010-four-stages-and-simpler-platform.md) (`oss` flavor paused, OPA dropped)
- **Date:** 2026-12-19
- **Builds on:** [ADR-0001](0001-aws-hosting-marketplace-open-core.md)

## Context
The Platform Core has twelve pillars: orchestration, isolated runtime, models, tools, context, memory, evaluation, identity, policy, governance, observability & cost, and events. Building all of them ourselves delays the product. The factory is hosted on AWS and sold on AWS Marketplace (ADR-0001), and Amazon Bedrock AgentCore offers managed runtime, memory, tool gateway, identity and observability services. The Community Edition must still run without AWS.

## Decision
1. Every pillar is defined as a **Core interface** with interchangeable **providers**. A **flavor** is a set of providers.
2. **Flavor A, AgentCore, is built first** (P1–P2) and is the Enterprise / Marketplace flavor: AgentCore Runtime, Memory, Gateway, Identity and Observability; Bedrock models; EventBridge; S3; a database (now DynamoDB, [ADR-0009](0009-dynamodb-records-and-ledger.md)).
3. **Flavor B, open source, is built second** (P3): Kubernetes sandboxes, our MCP Gateway, Postgres/pgvector, Keycloak + OpenBao, OpenTelemetry/Grafana. It powers the Community Edition.
4. Components that AgentCore does not provide are **ours in both flavors**: orchestration (Lambda durable functions on AWS, [ADR-0007](0007-orchestration-lambda-durable-functions.md)), the Gate Engine, the Context Engine, governed memory workflow, Eval service, and Cedar + OPA policy.
5. **No stage agent or Pack may call AWS SDKs directly**; only Core interfaces. A shared conformance suite keeps the flavors consistent.

## Consequences
- ✅ Faster time to a sellable Enterprise product; less infrastructure to run.
- ✅ Strong fit with the Marketplace and "runs in your AWS account" story.
- ⚠️ The runnable Community Edition moves from P1 to P3.
- ⚠️ Must validate AgentCore limits for coding workloads early (P1 spike).
- ⚠️ Discipline needed to keep interfaces provider‑neutral while only one flavor exists.

## Alternatives considered
- **Open source flavor first:** portable from day one, but slower to market and more to build before the first sale.
- **AgentCore only, no abstraction:** fastest short‑term, but makes the open source edition a rewrite.
