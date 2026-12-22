# ADR-0003: One PostgreSQL database; RDS or Aurora on AWS

- **Status:** Superseded by [ADR-0009](0009-dynamodb-records-and-ledger.md) (DynamoDB). Kept for history; PostgreSQL remains the plan for the non‑AWS `oss` flavor.
- **Date:** 2026-12-19
- **Builds on:** [ADR-0001](0001-aws-hosting-marketplace-open-core.md), [ADR-0002](0002-agentcore-first-provider-flavors.md)

## Context
Most factory state already lives outside a database: artifacts and code in **git**; reports, logs and the audit copy in **S3**; agent memory in **AgentCore Memory** (or Postgres in `local`/`oss`); traces in **CloudWatch/OTel**; events on **EventBridge**.

Three kinds of state still need (item 1 moved to Lambda durable functions by ADR‑0007; Postgres keeps items 2 and 3) a transactional, queryable store:
1. **Temporal workflow state:** pipelines and gates waiting days for humans. Temporal supports PostgreSQL, MySQL, Cassandra and SQLite (dev only), but not DynamoDB.
2. **Platform records:** orgs, projects, Work Items, runs, gate decisions, approvals, policies, agent registry. These need cross‑project queries (review inbox, analytics) and transactional approvals (no double approval, no lost decision).
3. **The Feedback Ledger:** append‑only, queried in many ways.

## Decision
1. Use **exactly one PostgreSQL 15+** for all three, in every flavor.
2. Application code targets **standard PostgreSQL only**, with no Aurora‑specific features, so it runs on Aurora, RDS, a customer's existing Postgres, or the open source Helm chart unchanged.
3. Defaults by sizing profile on AWS:

   | Profile | Database |
   |---|---|
   | Starter | RDS PostgreSQL, single instance (lowest cost) |
   | Standard | Aurora PostgreSQL Serverless v2, Multi‑AZ |
   | Enterprise | Aurora PostgreSQL provisioned, Multi‑AZ; Global Database optional for DR |
   | Bring your own | Any reachable PostgreSQL 15+ endpoint |
4. Do **not** add a second data store without a new ADR.

## Why Aurora for larger profiles
Storage replicated 6 ways across 3 AZs with fast failover; Serverless v2 scaling for bursty agent workloads; Global Database for DR; read replicas on shared storage; automated backups and point‑in‑time restore.

## Alternatives considered
- **Temporal Cloud:** removes only Temporal's share of the database; workflow data leaves the customer's account; extra vendor. Platform records still need a DB. Possible later as an option.
- **Step Functions + DynamoDB:** fully serverless on AWS, but the `oss` and `local` flavors would need a different orchestrator and data layer, so everything is built and tested twice. Conflicts with ADR‑0002.
- **Git as the database:** no transactions for approvals; slow cross‑project queries.
- **Aurora DSQL:** Postgres‑compatible but not every Postgres feature is supported; Temporal and our schema compatibility unproven. Revisit later.
- **Aurora for every profile:** Serverless v2 has a minimum capacity cost that is too high for evaluation installs.

## Consequences
- ✅ One code path across all flavors; simple operations; familiar to customer DBAs.
- ⚠️ Postgres becomes the critical dependency: backups, PITR and DR runbooks are release requirements (P3).
- ~~Temporal and platform data share one cluster~~ (no longer applies after ADR‑0007).
- ⚠️ Use separate schemas and connection pools (e.g. RDS Proxy for Lambda) for platform records and the Feedback Ledger.
