# ADR-0004: Orchestration: Temporal, running on Kubernetes (not a Kubernetes-native workflow engine)

- **Status:** Superseded by [ADR-0007](0007-orchestration-lambda-durable-functions.md) (Lambda durable functions). Kept for history; Temporal remains a candidate for the non‑AWS `oss` flavor.
- **Date:** 2026-12-19
- **Builds on:** [ADR-0002](0002-agentcore-first-provider-flavors.md), [ADR-0003](0003-single-postgres-database.md)

## Context
The question was whether to use Kubernetes instead of Temporal. They solve different problems:

| Layer | Answers | Examples |
|---|---|---|
| **Compute / scheduling** | *Where* does a process run, how is it restarted and scaled? | Kubernetes, ECS, AgentCore Runtime |
| **Durable workflow** | *What step comes next*, and how does that survive crashes and wait days for a human? | Temporal, Step Functions, Argo Workflows |

Kubernetes on its own has no notion of "Work Item at stage 4, waiting 3 days for an architect, then rework loop 2 of 3". So the real choice is between **Temporal (running on Kubernetes)** and a **Kubernetes‑native workflow engine** (Argo Workflows, Tekton, or our own operator with CRDs).

What the factory's orchestration must do:
1. Wait **days** for human approval, then continue (signals).
2. **Loops**: rework (stage → gate → stage) and reroute to earlier stages.
3. **Dynamic fan‑out**: the number of coder tasks is known only after Planning.
4. Survive restarts mid‑stage; idempotent retries.
5. Keep in‑flight runs on their original pipeline version during upgrades.
6. Thousands of long‑lived runs per customer, with history for audit.
7. Work in all flavors, including **`agentcore`, where agents don't run in Kubernetes pods at all**.

## Options

| Criterion | **Temporal on Kubernetes** | **Argo Workflows** | **Tekton** | **Own K8s operator (CRDs)** |
|---|---|---|---|---|
| Multi‑day human waits | ✅ Signals, no resources held | ⚠️ `suspend` step works; state kept in etcd/CRDs | ❌ Built for CI runs; approvals need custom tasks | ⚠️ We build it |
| Rework / reroute loops | ✅ Plain code loops | ⚠️ DAGs are acyclic; loops via recursion or retries | ❌ Awkward | ⚠️ We build it |
| Dynamic fan‑out | ✅ Child workflows | ✅ `withParam` | ⚠️ Limited | ⚠️ We build it |
| Versioning of in‑flight runs | ✅ Built in | ⚠️ Template edits affect runs | ⚠️ Limited | ⚠️ We build it |
| State storage at scale | ✅ Postgres (ADR‑0003) | ⚠️ etcd (object size limits); archive to a DB | ⚠️ etcd | ⚠️ etcd |
| Logic written in | TypeScript (same as the platform) | YAML | YAML | Go + YAML |
| Fits `agentcore` flavor (agents run outside K8s) | ✅ Activities call AgentCore | ⚠️ Pods only wrap API calls; main benefit lost | ❌ | ⚠️ |
| Fits `local` flavor | ✅ Single‑binary dev server | ❌ Needs a cluster | ❌ Needs a cluster | ❌ Needs a cluster |
| Extra components to operate | Temporal services (frontend, history, matching, worker) | Argo controller + server | Tekton controllers | Our controller |

**Lighter durable‑execution libraries** (e.g. DBOS on Postgres, Restate as a single binary) would avoid running Temporal services. They are less proven for this scale and feature set. Worth re‑evaluating if Temporal's operating cost becomes a problem for small Marketplace installs.

## Decision
1. **Temporal is the workflow engine**, with pipeline logic in TypeScript workflows.
2. **Kubernetes (EKS) is where Temporal and the control plane run**, deployed by our Helm chart. In the `oss` flavor Kubernetes also runs the agent sandboxes. In `agentcore` the sandboxes are AgentCore Runtime sessions.
3. Temporal persists to the single Postgres (ADR‑0003), in its own database/schema.
4. We do **not** use Argo or Tekton as the pipeline brain. Customers who already use Argo CD, Argo Workflows or Tekton for CI/CD are **integrated** as tools the Deploy and Build stages call (brownfield mode, 01 §3a).
5. Option kept open: **Temporal Cloud** for customers who prefer not to run it.

## Consequences
- ✅ Loops, long waits, dynamic fan‑out and versioning come built in; one programming model in every flavor.
- ✅ Kubernetes is still the runtime platform, so the deployment stays portable.
- ⚠️ Temporal adds services to operate; the Helm chart must ship sane defaults, health checks and upgrade runbooks.
- ⚠️ Team needs Temporal skills (deterministic workflow code, versioning rules).
