# ADR-0008: Control plane on Lambda and API Gateway (replaces EKS on AWS)

- **Status:** Proposed (accepted when the pull request that adds it is merged)
- **Date:** 2026-12-21
- **Builds on:** [ADR-0005](0005-python-core-language.md) (Python), [ADR-0006](0006-community-first-fully-open-source.md) (Community on AWS), [ADR-0007](0007-orchestration-lambda-durable-functions.md) (Lambda durable functions)
- **Updates:** [ADR-0001](0001-aws-hosting-marketplace-open-core.md) (no EKS)

## Context
EKS was chosen mainly to run Temporal. ADR-0007 removed Temporal, so on AWS the cluster would only host the API and the Console. Agents run in AgentCore, and heavy builds run in CodeBuild.

| | **Lambda + API Gateway** | ECS Fargate | EKS |
|---|---|---|---|
| Runs when idle | Nothing | Tasks and a load balancer | Cluster and nodes |
| Fits the orchestrator | Same compute model | Second model | Second model |
| To operate | No servers | Task sizing and scaling | Upgrades, nodes, networking |
| Long connections | API Gateway WebSocket | Native | Native |
| Steady heavy traffic | Can cost more | Better | Better |

## Decision
1. **Factory API:** FastAPI in a container image on **Lambda**, through the AWS Lambda Web Adapter, behind an **API Gateway REST API** with **AWS WAF**.
2. **Webhooks:** separate small Lambda functions on the same API Gateway. They verify the signature, publish to EventBridge and return quickly.
3. **Console:** static React files in **S3**, served by **CloudFront**.
4. **Live updates:** the Console refreshes every few seconds. An API Gateway WebSocket API can be added later ([ADR-0010](0010-four-stages-and-simpler-platform.md)).
5. **Database:** DynamoDB ([ADR-0009](0009-dynamodb-records-and-ledger.md)), so Lambda needs no connection pool, and no VPC in the Starter setup.
6. **Deploy work** runs in **CodeBuild projects**, one per runner pool, each with its own IAM role.
7. **No EKS and no Helm chart on AWS.** A non-AWS flavor is paused.
8. **Fargate is the fallback.** The API is an ordinary container image, so it can move without a rewrite.

## Rules this puts on the code
- API requests are short. Anything longer starts a durable execution and returns an id.
- No state in the process between requests. State lives in DynamoDB, S3 or the durable execution.
- API Gateway and Lambda limits (time, payload size) are checked in the spike and handled by returning S3 links for large files.

## Move the API to Fargate if
- cold starts miss the API response-time target after tuning, or
- steady traffic makes Lambda clearly more expensive, or
- a required feature needs connections API Gateway can't hold.

## Consequences
- ✅ No cluster to pay for, patch or upgrade.
- ✅ One compute model for the API, webhooks, Context Engine and orchestrator.
- ⚠️ Cold starts on the first request after a quiet period.
- ⚠️ Setups that require private networking pay for VPC endpoints or NAT.
- ⚠️ A later non-AWS flavor would need its own packaging.
