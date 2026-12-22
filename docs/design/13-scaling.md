# Software Factory — Scaling: Work Queue and Load Test (v0.1 draft)

> Designs gaps **B29** (work queue), **B30** (GitHub and CodeBuild limits) and **B31** (load test) from [05](05-design-review.md). Related: [03 sizing and pre-flight checks](03-aws-deployment-and-distribution.md) · [08 concurrency and failures](08-p1-gaps-design.md) · [ADR-0007](../adr/0007-orchestration-lambda-durable-functions.md) · [ADR-0009](../adr/0009-dynamodb-records-and-ledger.md)

## 1. What limits us
Lambda, durable functions and DynamoDB grow with demand. These limits don't grow by themselves (AWS and GitHub docs, checked 2026-12-21):

| Limit | Documented value | Effect on us |
|---|---|---|
| **CodeBuild builds at once** | **1** per environment size by default; can be raised | Checks would run one at a time. **Must be raised even for Starter** |
| **GitHub requests** | At least 5,000 an hour per app installation, up to 12,500 with more users and repos; 15,000 on Enterprise Cloud | Fine if we don't poll |
| **GitHub new content** (comments, pull requests and similar) | In general 80 a minute and 500 an hour | **Reached first** on a busy installation |
| **GitHub calls at once** | 100 | Needs one shared client |
| **Lambda functions at once** | 1,000 by default, lower in new accounts; can be raised | Shared by the API, webhooks and orchestrator |
| **Durable executions** | At least 5 million per Region | Not a concern. Waiting Work Items are cheap |
| **AgentCore sessions** | 5,000 in us-east-1; can be raised | Not a concern |
| **Bedrock tokens a minute** | Depends on the account and model | **Likely the main limit on agents** |
| **People** | — | Four approvals per full Work Item |

## 2. The work queue
**Before an agent run or a build starts, the orchestrator asks for a slot and waits.** Waiting uses a durable callback, so it has no compute charge.

```mermaid
sequenceDiagram
  participant O as Orchestrator<br/>(durable function)
  participant Q as sf-locks<br/>(DynamoDB)
  participant S as Scheduler<br/>(Lambda)
  participant A as Agent run or build
  O->>Q: ask for a slot (with callback id), then wait
  Q-->>S: wake up
  S->>S: choose who goes next
  S->>Q: grant, in one transaction
  S-->>O: callback: go
  O->>A: start
  A-->>O: finished
  O->>Q: give the slot back
  Q-->>S: wake up: choose the next one
```

### 2.1 Pools
Each pool has a limit. A request takes everything it needs in one transaction, or nothing.

| Pool | One slot is | Starter | Standard | Large |
|---|---|---|---|---|
| `agents` | One agent session | 5 | 25 | 100+ |
| `model.<tier>` | One run using that model tier | Set from the Bedrock quota | Same | Same |
| `builds.<size>` | One CodeBuild build | 5 | 25 | 100+ |

- **A slot is held only while work runs,** never while waiting for a person.
- **No deadlock:** an agent may wait for a build slot while it holds an agent slot, but a build never waits for an agent slot.
- **Limits stay below the AWS quota.** The scheduler never sets a pool above what the pre-flight check measured.

### 2.2 Who goes next
1. **Organisation, then project, with the lowest share in use.** Share means running slots divided by weight. All weights are 1 unless an admin changes them. A project with 500 waiting items gets no more than one with 2.
2. **Inside a project:** hotfixes first, then work already started, then new work. **Finishing beats starting.**
3. **Then the oldest.** A request that has waited 4 hours moves up one level, so nothing waits forever.

Caps still apply per organisation, project and repo. **One slot in ten, and at least one, is kept for hotfixes.** Running work is never stopped to make room.

### 2.3 Don't start more than people can review
If a project already has **10 items waiting for a person**, its new Work Items stay in the queue. Hotfixes and work already started continue. The Console says why: "Waiting: 10 reviews are open in this project."

### 2.4 When Bedrock throttles
Token use is hard to predict, so the limit adjusts itself:
- **Repeated throttling:** the `model.<tier>` limit drops by a quarter, at most once a minute.
- **Five quiet minutes:** it rises by one, up to its configured value.
- Running agents retry with backoff ([08 §4](08-p1-gaps-design.md)). Only new starts slow down.

### 2.5 When something breaks

| Problem | What happens |
|---|---|
| Scheduler crashes, or a wake-up is lost | A timer runs it every minute. The queue is in DynamoDB, so nothing is lost |
| Two schedulers run at once | Every grant is conditional on "still waiting" and "below the limit", so a slot can't be given twice |
| The callback is lost after a grant | The timer sends it again until the orchestrator confirms. A repeat has no effect |
| An agent dies and keeps its slot | Slots expire without a heartbeat. The session is **stopped first**, then the slot is freed |
| A counter drifts | The timer compares it with the slots really in use, corrects it and raises an alarm |

### 2.6 Where it's stored
Requests, slots and pool counters are in `sf-locks`. The scheduler has to see every organisation's requests, so these keys **don't start with the org id**. They hold only ids, numbers and times, and only the scheduler can read across organisations.

**Why not SQS:** its queues can't enforce our caps per project, hold back new work while reviews pile up, or show people their place in line.

## 3. GitHub limits
All GitHub API calls go through **one GitHub client**, including calls from agent tools.
- **Webhooks, not polling.** Reads are cached and sent as conditional requests.
- **Fewer writes.** AI review comments are posted as one review. A check is updated only when its result changes. Progress goes to the Console, not to GitHub comments.
- **Priority.** Approvals, merges and gate checks go first. A fifth of the allowance is kept for them.
- **Slowing down.** The client reads GitHub's rate-limit headers, obeys `retry-after`, and queues writes instead of failing.
- **Separate allowances.** Each GitHub organisation has its own app installation, with its own hourly allowance.

**Rough capacity:** if a Work Item creates about 15 pieces of content, 500 an hour allows about **33 Work Items an hour**. The 15 is an assumption; the P1 load test measures it.

## 4. What people see
- The queue in the Console: place in line, and why an item is waiting.
- Metrics: slots used per pool, wait time by project, throttling, GitHub allowance left, open reviews per project.
- Alarms: an item waits over 30 minutes while slots are free; a pool stays full for an hour; GitHub allowance falls below 20%.

## 5. Load test
**Goal:** prove the 5, 25 and 100 targets, and find what breaks first.

**Fake models, real AWS.** Agents run in real AgentCore sessions and do real Git and CodeBuild work. The model provider replays recorded answers with realistic delays. About 5% of runs use real models, to check that the fake ones behave alike.

GitHub traffic goes to a **fake GitHub** that applies the documented limits. We don't load-test GitHub itself.

| Phase | Agents at once | Duration | When |
|---|---|---|---|
| **P1** | 5 | 30 minutes | Before P1 is done |
| **P2** | 25 | 2 hours | Before the public beta |
| **P3** | 100 | 4 hours | Before 1.0 |

Scheduler rules are also tested on every change, on a laptop with a simulated clock.

### Scenarios

| # | Scenario | Passes when |
|---|---|---|
| 1 | **Steady:** target load for the full duration | No lost or duplicate work; slots stay 90% used while work is waiting |
| 2 | **Burst:** 500 items arrive at once | Limits are never exceeded; all items finish |
| 3 | **Noisy neighbour:** one project adds 500 items, another adds 5 | The small project's items start as soon as slots are freed, not after the 500 |
| 4 | **Throttling:** the model provider refuses half the calls for 10 minutes | New starts slow down, no run fails for good, and speed returns within 30 minutes |
| 5 | **Crash:** scheduler, orchestrator and some agents are killed | Everything continues; no slot stays lost for more than 5 minutes |
| 6 | **Slow people:** 1,000 items wait for approval for 3 days | No compute charge while waiting; all resume (runs on its own, in the background) |
| 7 | **GitHub limit:** the hourly content allowance runs out | Approvals and merges still go through; other writes catch up later |
| 8 | **Tenants:** two organisations at full load | No data or slots leak between them |

### Targets to measure

| Measure | First target |
|---|---|
| Slot granted when one is free | 95% within 10 seconds |
| API response | 95% within 500 ms |
| Webhook accepted | 95% within 2 seconds |
| Platform cost per Work Item, without models | Recorded, then no more than 10% worse per release |

### Cost
One hour of an agent session costs about **$0.24** (2 vCPU busy 40% of the time, 8 GB, prices from the [spike plan](../spikes/spike-01-agentcore.md)). The P3 run is 400 session-hours, so about **$100** for sessions. Builds and the 5% real-model runs come on top. Each test runs in a separate AWS account with a budget alarm, and stops by itself at its spending limit.

## 6. Phases

| Phase | Queue | Limits and tests |
|---|---|---|
| **P1** | `agents` and `builds` pools, project cap, oldest first, expiry and timer | One GitHub client; CodeBuild quota check; 5-agent test |
| **P2** | Fair shares, priorities, hotfix reserve, review limit, automatic model limit, Console view | GitHub priorities; 25-agent test |
| **P3** | Weights and caps set by organisations | 100-agent test |

The numbers for limits, waiting times and targets are **starting values**. The tests exist to correct them.
