# ADR-0008: Control plane on Lambda and API Gateway (replaces EKS on AWS)

- **Status:** Proposed (accepted when the pull request that adds it is merged)
- **Date:** 2026-12-21
- **Builds on:** [ADR-0005](0005-python-core-language.md) (Python), [ADR-0006](0006-community-first-fully-open-source.md) (Community on AWS), [ADR-0007](0007-orchestration-lambda-durable-functions.md) (Lambda durable functions)
- **Updates:** [ADR-0001](0001-aws-hosting-marketplace-open-core.md) and [ADR-0003](0003-single-postgres-database.md) (no EKS; database access from Lambda)

## Context
EKS was chosen mainly to run Temporal. ADR-0007 removed Temporal, so on AWS the cluster would only host the API and the Console. Agents run in AgentCore, and heavy builds run in CodeBuild.

| | **Lambda + API Gateway** | ECS Fargate | EKS |
|---|---|---|---|
| Runs when idle | Nothing | Tasks and a load balancer | Cluster and nodes |
| Fits the orchestrator | Same compute model | Second model | Second model |
| To operate | No servers | Task sizing and scaling | Upgrades, nodes, networking |
| Long connections | API Gateway WebSocket | Native | Native |
| Database connections | Needs care (below) | Normal pools | Normal pools |
| Steady heavy traffic | Can cost more | Better | Better |

## Decision
1. **Factory API:** FastAPI in a container image on **Lambda**, through the AWS Lambda Web Adapter, behind an **API Gateway REST API** with **AWS WAF**.
2. **Webhooks:** separate small Lambda functions on the same API Gateway. They verify the signature, publish to EventBridge and return quickly.
3. **Console:** static React files in **S3**, served by **CloudFront**.
4. **Live updates:** an **API Gateway WebSocket API**. The Console falls back to polling.
5. **Database access:** Lambda functions run in the VPC. Starter caps Lambda concurrency to protect the database. Standard and Large add **RDS Proxy**.
6. **Deploy work** runs in **CodeBuild projects**, one per runner pool, each with its own IAM role.
7. **No EKS and no Helm chart on AWS.** Helm is only for the later non-AWS `oss` flavor.
8. **Fargate is the fallback.** The API is an ordinary container image, so it can move without a rewrite.

## Rules this puts on the code
- API requests are short. Anything longer starts a durable execution and returns an id.
- No state in the process between requests. State lives in PostgreSQL, S3 or the durable execution.
- API Gateway and Lambda limits (time, payload size) are checked in the spike and handled by returning S3 links for large files.

## Move the API to Fargate if
- cold starts miss the API response-time target after tuning, or
- steady traffic makes Lambda clearly more expensive, or
- a required feature needs connections API Gateway can't hold.

## Consequences
- ✅ No cluster to pay for, patch or upgrade. The database is the main always-on cost.
- ✅ One compute model for the API, webhooks, Context Engine and orchestrator.
- ⚠️ Cold starts on the first request after a quiet period.
- ⚠️ Lambda bursts can exhaust database connections without the limits above.
- ⚠️ Private networking (VPC endpoints or NAT) has its own running cost.
- ⚠️ The later `oss` flavor needs its own packaging, and shares less deployment code with AWS.
