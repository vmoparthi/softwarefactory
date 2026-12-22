# Software Factory — Intake and Triggers (v0.1 draft)

> How ideas and events become Work Items. Related: [01 stages](01-architecture.md) · [04 §3.12 Events](04-platform-core.md) · [06 threat model](06-security-threat-model.md) · [07 domain model](07-domain-model.md) · [roadmap](roadmap.md)

## 1. Principles
1. **Event‑driven at the edges, workflow‑driven inside.** Events start or feed work; a durable execution (Lambda durable functions) carries each Work Item from stage to stage.
2. **Every source becomes the same thing:** a normalised **Intake Event**, then (maybe) a **Work Item**.
3. **Noise never reaches the pipeline.** Duplicates are merged, low‑value events are dropped or parked, and every source has rate and budget limits.
4. **Automatic doesn't mean unreviewed.** By default, a person confirms any Work Item created from an automatic source before work starts.
5. **Event content is untrusted data.** Issue text, alert messages and feedback can contain prompt injection; they are tagged as data and never treated as instructions (threat T1).

## 2. Sources

| Source | Connector | Typical Work Item | Phase |
|---|---|---|---|
| Person (CLI, API) | Built in | Any | **P1** |
| GitHub issues and PR comments | GitHub App webhook (label `factory`, or `/factory …` command) | Feature, bug, fix | **P1** |
| Console and Slack/Teams | Built in / chat app | Any | P3 |
| Jira, Linear, Azure Boards | Webhook + two‑way sync | Feature, bug | P2 |
| Schedules | EventBridge Scheduler (`agentcore`) / cron (`local`, `oss`) | Dependency or runtime upgrade, re‑baseline | P2 |
| Security feeds | CVE / advisory feed matched against SBOMs | Security patch | P2 |
| Monitoring and incidents | CloudWatch alarms, PagerDuty, Datadog webhooks | Incident fix | P3 |
| User feedback | Support/feedback tool webhooks or batch import | Feature request, bug | P4 |
| The factory itself | Internal events (drift found, reroute after deploy, failed deploy) | Fix‑forward, drift fix | P2 |

## 3. The intake flow

```mermaid
flowchart LR
  S[Sources] --> R[1 Receive<br/>verify signature]
  R --> N[2 Normalise<br/>Intake Event]
  N --> D[3 Correlate<br/>& de-duplicate]
  D --> T[4 Triage agent<br/>worth doing? type, priority]
  T --> P[5 Policy<br/>limits, budget, approval rule]
  P --> C{6 Confirm}
  C -- person approves --> W[Work Item → pipeline]
  C -- auto-allowed --> W
  T -- not worth it --> X[Dropped or parked<br/>with reason]
  C -- rejected --> X
```

| Step | What happens | Notes |
|---|---|---|
| **1 Receive** | Webhook endpoint or poller accepts the event and **verifies its signature** (GitHub, Jira, PagerDuty secrets) and sender allow‑list. Unsigned or unknown events are rejected | Fast acknowledgement; processing is asynchronous |
| **2 Normalise** | Converted to a standard **Intake Event** (CloudEvents format): source, type, subject (repo, service, component), payload, links, received time | Payload text tagged as untrusted |
| **3 Correlate & de‑duplicate** | A **correlation key** groups related events (e.g. `alert:service-x:error-rate`, `cve:CVE-ID:project-y`, `issue:repo#123`). Events with a key that already has an open Intake Event or Work Item are **attached** to it instead of creating a new one | 50 alerts for one outage → 1 Work Item with 50 linked events |
| **4 Triage** | A **Triage agent** (fast Claude model) reads the event plus context (project, recent Work Items, ownership) and proposes: worth doing?, Work Item type, project and component, priority, summary, and initial acceptance criteria if possible | Uses only read tools; its proposal is structured output |
| **5 Policy** | Checks per‑source **rate limits**, **budgets**, quiet hours, and which **confirmation rule** applies | Over limit → parked, owner notified |
| **6 Confirm** | Depending on the rule: a person confirms (default for automatic sources), or the Work Item is created directly (e.g. a person's own CLI request, or sources an admin marked as trusted) | Confirmation happens in GitHub, Console or chat |

The Work Item then enters the normal pipeline, starting at **Intake** (stage 1), where the Intake agent clarifies the brief. For small, well‑defined items (e.g. dependency bumps) the pipeline profile can skip ahead (08 §3.3).

## 4. Trigger rules (configuration)
Trigger rules map sources to Work Items. They are policy‑as‑code, versioned and gated like other policies.

```yaml
triggers:
  - id: github-issue-label
    source: github.issues
    when: { action: labeled, label: factory }
    project: from_repo
    work_item: { type: from_triage }
    confirm: none                      # a person already chose to label it
    limits: { per_hour: 20 }

  - id: weekly-deps
    source: schedule
    when: { cron: "0 6 * * MON" }
    project: all_onboarded
    work_item: { type: upgrade, pipeline_profile: chore }
    confirm: human                     # default for automatic sources
    limits: { per_project_per_week: 1, budget_usd: 20 }

  - id: cve-high
    source: security.advisory
    when: { severity_gte: high, matches_sbom: true }
    correlation_key: "cve:{{cve_id}}:{{project}}"
    work_item: { type: security_patch, priority: high }
    confirm: human
    limits: { per_day: 10 }

  - id: prod-error-rate
    source: monitoring.alert
    when: { service_tier: prod, alarm: error_rate }
    correlation_key: "alert:{{service}}:error_rate"
    window: 30m                        # merge events within this window
    work_item: { type: bug, priority: urgent }
    confirm: human                     # never auto-start on alerts by default
    limits: { per_day: 5 }
```

**Guardrails on trigger rules**
- `confirm: none` is allowed only for sources where a person already made the decision (labelling an issue, running the CLI) or for sources an org admin explicitly trusts.
- Each rule has hard limits; a rule that keeps hitting its limit is flagged for review.
- Org guardrails can forbid automatic sources for some projects entirely.

## 5. Running Work Items also receive events
Events don't only create work; they also **feed** work already in progress. These are delivered to the waiting durable execution as **callbacks**:

| Event | Delivered to |
|---|---|
| Human approval / changes / reroute (GitHub review, Console, chat) | The waiting gate |
| CI results from external CI | The Testing or Build stage |
| Deploy health and canary results | The Deploy stage |
| New comments on the original issue | The Work Item (added as context, as untrusted data) |
| New correlated events (more alerts) | The Work Item's event list; may raise priority |

## 6. Where it runs

| Part | `agentcore` (AWS) | `local` | `oss` |
|---|---|---|---|
| Webhook receiver | API endpoint on the factory API (behind ALB + WAF) | Factory API | Factory API |
| Event bus | **EventBridge** (custom bus per installation) | In‑process bus | NATS/Kafka optional |
| Schedules | **EventBridge Scheduler** | cron in the worker | Kubernetes CronJob |
| Correlation, triage, policy | Durable execution per correlation key (an "intake workflow"), lease in DynamoDB | Same under SAM local | Flavor's orchestrator |
| Storage | Intake Events in DynamoDB; raw payloads in S3 | DynamoDB Local + local disk | Postgres + object store |

Because the intake workflow is keyed by correlation key (one lease per key), the factory ensures that events with the same key are processed one at a time. This makes de‑duplication reliable.

## 7. Security
- Signature verification and sender allow‑lists on every webhook; replay protection (timestamp + event id).
- Payload size limits; attachments not fetched automatically.
- Payload text is **untrusted** everywhere downstream (Context Engine tagging; 06 T1).
- The Triage agent has **read‑only** tools and cannot start work by itself; Work Item creation is a platform action governed by policy.
- Per‑source budgets stop "denial of wallet" floods (06 T13).

## 8. Metrics
Events received per source, merge (de‑duplication) ratio, triage accept/drop rates, confirmation time, Work Items created per source, cost per source, and rules hitting limits.

## 9. Roadmap
| Phase | Intake capabilities |
|---|---|
| **P1** | CLI/API requests; GitHub issue label and `/factory` command; signature verification; simple de‑duplication by issue |
| **P2** | Intake Event model; correlation keys; Triage agent; trigger rules with limits and confirmation; schedules; CVE feed; Jira; internal events |
| **P3** | Monitoring and incident sources; Slack/Teams and Console intake; intake metrics |
| **P4** | User feedback sources; learning which events are worth doing from past confirm/reject decisions |
