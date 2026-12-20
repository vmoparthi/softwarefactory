# ADR-0007: Orchestration with AWS Lambda durable functions (replaces Temporal)

- **Status:** Accepted
- **Date:** 2026-12-19
- **Supersedes:** [ADR-0004](0004-orchestration-temporal-on-kubernetes.md) (Temporal on Kubernetes)
- **Updates:** [ADR-0003](0003-single-postgres-database.md) (Postgres no longer stores workflow state)

## Context
The direction is now **AWS services only** for the Community edition on AWS. Temporal would be the one large self‑run component: a cluster on EKS plus its own database. AWS offers two managed alternatives:

| | **Lambda durable functions** | **Step Functions** |
|---|---|---|
| Pipeline logic written in | **Python** (durable execution SDK) | State machine definition (JSON/YAML) |
| Long waits (human approval) | Callbacks (`create_callback` / `wait_for_callback`), resumed with `SendDurableExecutionCallbackSuccess`; **no compute charge while waiting** | Task tokens (`waitForTaskToken`) |
| Max duration | Up to **1 year** per execution | Up to 1 year (Standard) |
| Crash safety | Steps checkpointed; finished steps not re‑run on replay; built‑in retries | Built in |
| Fan‑out / nesting | Parallel, Map, child contexts | Map, nested state machines |
| Limits | 30,000 operations and 100 MB stored data per execution | 25,000 history events; 256 KB payloads |
| Local testing | SAM CLI (`sam local`, local callbacks) | Limited emulation |
| AWS guidance | Logic tightly coupled to code in Lambda | Visual, cross‑service workflows with native integrations |

(Facts from the AWS Lambda durable functions docs and pricing pages, read 2026‑12‑19.)

Plain Lambda functions alone can't orchestrate: one invocation can't wait days for a person.

## Decision
1. **Lambda durable functions are the orchestrator.** One durable execution per Work Item (`PipelineRun`), a child context per stage, callbacks for human approvals and other external events (CI results, deploy health, agent run completion).
2. **Plain Lambda functions** handle short jobs: webhooks, Context Engine, gate checks, callback senders.
3. **Step Functions is not used for now.** It stays an option for visual, cross‑service workflows if needed later.
4. **Orchestration becomes a provider interface** like the other pillars. `agentcore` uses durable functions; `local` uses the same code under SAM local; the future non‑AWS `oss` flavor chooses its own orchestrator (Temporal remains a candidate there).
5. **Postgres no longer stores workflow state**; it keeps platform records and the Feedback Ledger (ADR‑0003 updated).

## How the main patterns map
| Need | Durable functions pattern |
|---|---|
| Stage → gate → next stage, rework loops, reroute | Plain Python loops inside the durable handler; each stage as a child context |
| Agent run in AgentCore Runtime | Step starts an async agent run and passes a callback id; the run's completion handler calls `SendDurableExecutionCallbackSuccess` |
| Human approval in GitHub | Callback id stored with the gate; GitHub review webhook Lambda resumes it |
| Parallel coders | `map` / `parallel` over the Planner's tasks |
| Deploy lock, one‑at‑a‑time intake per correlation key | Lease row in Postgres (conditional insert with expiry) taken in a step; released in a step |
| In‑flight runs keep their code version | Start executions on a published **version or alias** (verify behaviour in the spike) |
| Long pipelines | Child durable executions per stage if a Work Item nears 30,000 operations or 100 MB |

## Consequences
- ✅ No orchestrator cluster or workflow database to run; pay per use; no charge while waiting for people.
- ✅ Pipeline logic stays in Python and is testable locally with SAM.
- ✅ Native fit with EventBridge, AgentCore and CodeBuild through Lambda.
- ⚠️ Handler code is replayed on resume, so it must be **deterministic** (same rule as Temporal); enforce with lint rules and tests.
- ⚠️ Per‑execution limits (30,000 operations, 100 MB) require passing references and splitting long pipelines.
- ⚠️ Region support and maximum wait/callback behaviour must be confirmed in the AgentCore spike (not fully stated in the docs read).
- ⚠️ With Temporal gone, EKS mainly hosts the API and Console. **Open question:** move the control plane to Lambda + API Gateway or ECS Fargate (separate ADR).
