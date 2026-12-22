# Software Factory — Platform Core (v0.1 draft)

> Decisions: [ADR-0002](../adr/0002-agentcore-first-provider-flavors.md), updated by [ADR-0006](../adr/0006-community-first-fully-open-source.md) (Community first, fully open source), [ADR-0010](../adr/0010-four-stages-and-simpler-platform.md) (four stages, simpler platform) and [ADR-0005](../adr/0005-python-core-language.md) (Python). Related: [01](01-architecture.md) · [02](02-platform-capabilities.md) · [03](03-aws-deployment-and-distribution.md)

## 1. What the Platform Core is

The Platform Core is the set of **shared services every agent, stage and Pack uses**. Stage agents never talk to AWS, a database or a model provider directly. They talk to Core interfaces. Each interface has **providers**, and a **flavor** is a set of providers deployed together.

```
Experience     Console · CLI · API/SDK · Chat · IDE
Delivery       Intake · Onboarding · Pipelines (Define · Design · Build · Ship) · Operate
──────────────────────────── PLATFORM CORE ────────────────────────────
 Execution     1 Orchestration   2 Isolated Runtime   3 Models   4 Tools
 Intelligence  5 Context         6 Memory
 Trust         7 Identity        8 Policy     9 Governance     10 Evaluation
 Operations    11 Observability & Cost                12 Events & Integration
 Cross-pillar  Human Feedback Loop (§3.13)
──────────────────────────────── PROVIDERS ────────────────────────────
 agentcore (AWS)             local (developer laptops, CI)
Ecosystem      Stack · Cloud · Agent · Policy · Tool Packs
```

New pillars compared with the earlier docs: **Evaluation** (10) and **Events & Integration** (12). Pillars that were thin before and are now fully designed here: **Context**, **Memory**, **Tools** (Tool Gateway) and **Identity** (agent identity and delegation).

**Why Evaluation is in Trust:** gates judge the *work* (this spec, this code); evals judge the *workers* (this agent version, prompt, model, tool or memory rule) and decide what may ship. That is quality control, next to Governance.

### Flavors

| | **`agentcore`** (build first: Community default on AWS) | **`local`** (build first, alongside) |
|---|---|---|
| Target | **Open source Community edition deployed in the user's AWS account** ([ADR-0006](../adr/0006-community-first-fully-open-source.md)) | Developers' laptops, our CI, contributors, demos |
| Approach | **Amazon Bedrock AgentCore** managed services wherever they exist | Everything in Docker Compose on one machine; fake or real model provider |
| Production‑safe? | Yes | **No** (container isolation only; single user) |
| Selected by | `platform.flavor: agentcore` | `platform.flavor: local` |
| Mixing | Per‑pillar overrides via `providers.<pillar>` | Same (e.g. `local` with real Bedrock) |

**A non‑AWS flavor (`oss`) is paused** ([ADR-0010](../adr/0010-four-stages-and-simpler-platform.md)). The provider interfaces stay, so it can be added later without rewriting agents or packs.

**Why `local` exists (gap B1):** with AgentCore first, every developer and CI run would otherwise need an AWS account. `local` runs the conformance suite offline, and gives contributors a way in. It also keeps the interfaces honest, because two sets of providers must pass the same tests.

> AgentCore feature availability changes quickly (some features have been in preview). **Before each phase, check the current AgentCore docs** for GA status, regions, quotas and limits, and update this section. The installer's pre‑flight checks ([03 §4](03-aws-deployment-and-distribution.md)) catch problems in customer accounts.

---

## 2. Pillar‑to‑provider map

| # | Pillar | `agentcore` | `local` |
|---|---|---|---|
| 1 | Orchestration | **Lambda durable functions** (one durable execution per Work Item; callbacks for approvals); plain **Lambda** for short jobs | Same code under **SAM local** |
| 2 | Isolated Runtime | **AgentCore Runtime** (session‑isolated microVMs); **AgentCore Code Interpreter & Browser**; **CodeBuild** for heavy builds | One **Docker container** per agent run (rootless, no host mounts, restricted network) |
| 3 | Models | **Amazon Bedrock** (any model), cross‑region inference, prompt caching, **Bedrock Guardrails** | **Fake provider** (recorded responses, for tests) or real Bedrock with the developer's own AWS sign-in |
| 4 | Tools | **AgentCore Gateway** (MCP endpoint, API/Lambda targets, tool search) | Our **MCP Gateway** |
| 5 | Context | Our **Context Engine**: linked documents + repo map in **S3**; agents search the code in their sandbox. No vector store at first | Same, on local disk |
| 6 | Memory | **AgentCore Memory** + our governance layer | Our Memory service on **DynamoDB Local**, keyword search only |
| 7 | Identity | Customer IdP (Okta/Entra) or **Cognito**; **AgentCore Identity** for agents + token vault; **STS / IAM** for cloud | Single dev user; tokens from env/file vault |
| 8 | Policy | **Cedar** (AgentCore Policy at the Gateway where available, else our Cedar engine); gate rules in our Gate Engine; infrastructure rules in **Checkov** | Cedar library, same Gate Engine and Checkov |
| 9 | Governance | Our Gate Engine + Feedback Ledger (**DynamoDB**); audit in **S3 Object Lock** + **CloudTrail** | Gate Engine + Ledger; audit to local MinIO |
| 10 | Evaluation | Eval runner as a **Lambda durable function**; scoring with **AgentCore Evaluations** (offline and online) + our deterministic checks; datasets and results in **S3**; dashboards in **CloudWatch** | Eval service; results on disk; **runs in CI** |
| 11 | Observability & Cost | **AgentCore Observability** → CloudWatch, OTel; cost tags + CUR + our meter | OTel → console / Jaeger |
| 12 | Events & Integration | **EventBridge** | In‑process bus + webhooks |

**Records and Feedback Ledger:** **DynamoDB** in `agentcore`, **DynamoDB Local** in `local`, both behind the same storage interfaces ([ADR-0009](../adr/0009-dynamodb-records-and-ledger.md)). Workflow state lives in the orchestrator ([ADR-0007](../adr/0007-orchestration-lambda-durable-functions.md)). Everything else lives in Git, the object store or the Memory provider.

Same in both flavors: the Gate Engine, the Context Engine, pipeline definitions, Pack formats, the API, the Console and the CLI. **Everything users and Pack authors see is identical; only the providers underneath change.**

---

## 3. Pillar designs

### 3.1 Orchestration
> Why Lambda durable functions (and not Temporal or Step Functions): [ADR-0007](../adr/0007-orchestration-lambda-durable-functions.md). Concurrency, deploy locks and failure handling: [08](08-p1-gaps-design.md).

Two levels:
- **Macro (pipeline):** one **durable execution** per Pipeline Run, written in Python; a child context per Stage, with its steps inside. Gates are durable steps; human approvals are **callbacks** that can wait for days with no compute charge (resumed with `SendDurableExecutionCallbackSuccess`). Rework loops, retries, timeouts and escalation live here.
- **Micro (inside a stage):** the agent loop running inside the Runtime: planning, tool calls, sub‑agents. One coder agent works through the task plan by default. For large work (P2), independent tasks become a durable **map/parallel** fan‑out, each with its own Runtime session, then a merge step.

**AgentCore flavor:** a step calls `InvokeAgentRuntime` asynchronously with a session id per agent run and a callback id; the run's completion handler resumes the durable execution. Handler code is deterministic (it is replayed on resume); all side effects happen inside steps. The session id is stored on the `AgentRun` record for tracing and replay.

### 3.2 Isolated Runtime
| Requirement | Design |
|---|---|
| One sandbox per agent run | AgentCore Runtime session (microVM isolation) per `AgentRun` |
| Toolchains per stack | Stack Pack ships a **runtime image** (e.g. Node 22 + pnpm + git) pushed to ECR; the agent container is built on a common factory base image |
| Code execution | Inside the session, plus **AgentCore Code Interpreter** for throwaway analysis |
| Web access (docs, UI tests) | **AgentCore Browser** tool, behind egress policy |
| Heavy builds (Docker images, large compiles) | Delegated to **CodeBuild** by a build tool; the agent never needs Docker‑in‑Docker |
| Long work | Session limits respected by splitting work into tasks; the durable execution resumes across sessions; workspace state lives in git, not in the sandbox |
| Network | Runtime in **VPC mode** with egress via allow‑listed endpoints (git host, package mirrors, Bedrock, Gateway) |
| Credentials | None baked in; per‑run credentials from Identity (§3.7) |

**Built so far (P1, local): the test sandbox.** Generated tests can run in a new Docker container each time (`DockerSandbox`).
- **Blocked:** network, this computer's files, extra privileges, and writing anywhere except a temporary folder in memory.
- **Limited:** 1 GB of memory, 2 processors, 256 processes, the test time, and the size of the result.
- **In and out:** the code is streamed in, so no folder is shared. One result comes out, and it is treated as text from the tested code.
- **Image:** Python and pytest only, pinned by hash. Only building the image uses the network. Update the pins in `sandbox_image/`.
- If Docker can't run, that is an error and the step is retried. It never counts as a pass.
- `NoSandbox` is for prepared code only. `LocalFactory` refuses a real model with it.

**Limits:** a container shares the Linux kernel with its host, so this is weaker than the microVMs of AgentCore. The project's own dependencies aren't installed yet, so tests can only use Python and pytest. Code inside the tests could still forge its own report, so changes to test settings go to a person.

### 3.3 Models (Model Gateway)
**Built so far (P1):** `BedrockModel` works with any Bedrock model that accepts messages and system prompts. `models.yaml` maps each tier to a model id and sets a token limit for a run. The reply format is part of the instructions, and every reply is checked ([ADR-0011](../adr/0011-any-model-through-bedrock.md)). Not built yet: fallback models, prompt caching, guardrails and limits in money.

**Parked:** Amazon Bedrock Gateway and smart routing, until they leave gated preview (ADR-0011).

- **One internal API** for all model calls; agents never call providers directly.
- **Routing by step and task**, set in policy:

  | Use | Model tier (example) |
  |---|---|
  | Architecture, AI review, security review | `deep`: a most capable model |
  | Code, tests | `balanced`: good at code for its price |
  | Triage, summarising, classification | `fast`: quick and cheap |
- **Prompt caching** for stable context prefixes (role prompt, conventions, repo map) to cut cost and latency.
- **Fallback:** another region, inference profile or model on Bedrock.
- **Guardrails:** Bedrock Guardrails for PII and content filters.
- **Budgets enforced here:** each call carries `org/project/workitem/stage/agentRun` tags; the gateway refuses calls once a budget is spent.
- **Model upgrades are governed:** a new model version must pass the Eval suite (§3.10) and get approval before routing changes.

### 3.4 Tools (Tool Gateway)
| Capability | Design |
|---|---|
| Single MCP endpoint per agent run | Agents see one MCP server; the Gateway fans out to targets |
| Tool targets | In‑sandbox tools (filesystem, shell, git, test runner); remote tools: GitHub/GitLab, Jira, scanners, IaC plan/apply, cloud deploy, CodeBuild; Lambda and OpenAPI targets |
| Tool registry | Every tool has a name, version, owner, risk level (read / write / deploy / destructive) and input schema; Tool Packs register tools |
| Permissions | Allowed tools = step allow‑list ∩ agent identity permissions ∩ delegating user's permissions; evaluated by Policy (§3.8) **on every call** |
| Tool search | Agents get a small default tool set plus semantic search for the rest, so tool descriptions don't flood the context |
| Outbound auth | Gateway injects credentials from the Identity token vault; the agent never sees raw tokens |
| Limits & audit | Per‑tool rate limits, timeouts, payload size caps; every call logged with inputs (redacted), outputs and decision |
| High‑risk tools | `deploy` and `destructive` tools only callable when the related gate is approved (checked through a gate token) |

**AgentCore flavor:** AgentCore Gateway hosts remote targets; in‑sandbox tools run in the Runtime. **`local`:** our MCP Gateway with the same registry format.

### 3.5 Context (Context Engine)
Builds the input for **every** agent invocation. Same engine in both flavors.

```mermaid
flowchart LR
  R[Role prompt - stage] --> A
  C[Conventions - Stack Pack + org standards] --> A
  P[Policy constraints - allowed tools, rules] --> A
  T[Task + acceptance criteria] --> A
  U[Upstream artifacts - via traceability graph] --> A
  K[Repo map] --> A
  M[Relevant memories] --> A
  F[Gate feedback - on rework] --> A
  A[Assembler] --> B[Budget allocator + ranking]
  B --> X[Compaction / summarise overflow]
  X --> O[Final context: stable cached prefix + dynamic suffix]
```

| Concern | Design |
|---|---|
| Ordering for caching | Stable parts first (role, conventions, repo map) so prompt caching hits; task‑specific parts last |
| Token budgets | Per stage, e.g. Design 60% artifacts / 20% memory / 20% code; configurable |
| Retrieval | A **repo map** (files, symbols, dependencies), refreshed on each merge. The agent then searches the code itself, like a developer would. Vector search is added only if evals show agents miss relevant code ([ADR-0010](../adr/0010-four-stages-and-simpler-platform.md)) |
| Upstream artifacts | Pulled by link, not by search: the Coder always gets its task, the related stories and the relevant design sections |
| Untrusted content | Repo files, issues and web pages are marked as data; instructions inside them are not followed |
| Explainability | Each agent run stores a **context manifest** (what was included and why) for debugging and audit |

### 3.6 Memory
| Scope | Lives for | Examples | AgentCore namespace (example) |
|---|---|---|---|
| **Run** (short‑term) | One agent run | Working notes, tool results | Short‑term events, session = `agentRunId` |
| **Work Item** | Until the Work Item closes | Decisions taken, open questions, rework history | `/org/{o}/project/{p}/workitem/{w}` |
| **Project** | Project lifetime | Architecture decisions, known pitfalls, reviewer preferences for this repo | `/org/{o}/project/{p}` |
| **Org** | Indefinite | Standards learned from reviews across projects | `/org/{o}` |

| Memory type | Meaning | Written by |
|---|---|---|
| Episodic | What happened (summaries of runs and gates) | Automatic, at the end of each run |
| Semantic | Facts and decisions ("the service uses Postgres, not DynamoDB") | Extracted automatically, linked to its source artifact |
| Procedural | Rules learned ("always add idempotency keys to payment handlers") | Proposed by agents from repeated human feedback; **needs human approval** before use |
| Preference | How specific reviewers or teams like things | Extracted from review comments |

Most project and org memories come from human gate feedback, through the **feedback ladder** in §3.13.

**Governed memory (important for safety and trust):**
- Project and org memories that change agent behaviour (procedural) go through an **approval gate**, just like code.
- Every memory records its **source** (run, artifact, comment) and can be traced, edited or deleted.
- **Poisoning defence:** memories extracted from untrusted content are tagged and never promoted to procedural memory automatically.
- **Tenant isolation:** namespaces are enforced by Identity and Policy; one org can never read another's memory.
- **Retention:** configurable per scope; deleting a project deletes its memories.

**AgentCore flavor:** AgentCore Memory, with short‑term events for runs and long‑term strategies (semantic, summary, user‑preference, custom) for the higher scopes. Our Memory service adds the approval workflow, source links and audit on top.

### 3.7 Identity
| Principal | How it is identified | Provider (`agentcore`) |
|---|---|---|
| Human user | SSO through the customer IdP (SAML/OIDC); SCIM for provisioning | Okta/Entra/Cognito |
| Agent definition | Workload identity per agent type and version (e.g. `coder@1.4`) | AgentCore Identity · our identity service |
| Agent run | Short‑lived credential per run, bound to the run's session | AgentCore Identity |
| Pack / tool | Signed publisher identity; tool registered with an owner | Registry signing (cosign) |
| Cloud access | STS role per environment, assumable only from the matching runner/session after gate approval | IAM / STS · OIDC federation |

**Delegation (on‑behalf‑of):** every agent run carries **who started the Work Item** and **which agent is acting**. What an agent can do = *agent permissions* ∩ *delegating user's permissions* ∩ *policy for this stage and environment*. An agent can never do more than the human it acts for.

**Token vault:** OAuth tokens for GitHub, Jira, Slack and similar are stored in the vault (AgentCore Identity or Vault). The Tool Gateway uses them; agents never see them. Where a tool needs user consent (three‑legged OAuth), the user grants it once in the Console.

### 3.8 Policy
| Enforcement point | Question answered | Engine |
|---|---|---|
| **Tool call** (every call) | May this agent, for this user, call this tool with these arguments now? | **Cedar** (AgentCore Policy at the Gateway when available; otherwise Cedar in our Gateway) |
| **Gate** | Do these results meet the bar to move on? Who must approve? | **Gate Engine** (Python): built‑in rules, configured in YAML |
| **Infrastructure plan** | Is this infrastructure change allowed? Is it risky enough to stop for a person? | **Checkov** on the plan, with rules from Cloud and Policy Packs. The Gate Engine reads the plan and cost change to decide if it's risky (deletes, replacements, wider access, cost) |
| **Model call** | Is this content allowed; is the budget left? | Guardrails + Model Gateway budget rules |
| **Memory write** | May this memory be stored or promoted? | Cedar + approval workflow |
| **Data access** | Which namespaces, repos and artifacts can this principal read? | Cedar |

- **Policy layers:** Org guardrails (cannot be weakened) → Workspace → Project → Stage.
- **Policy as code**, versioned in git, tested in CI, changes go through their own gate.
- **One policy language:** Cedar answers "can X do Y on Z". Gate rules are plain Python, so they're easy to test and debug. **Packs can only configure gate rules in YAML; they can't add code to the Gate Engine.** OPA was dropped ([ADR-0010](../adr/0010-four-stages-and-simpler-platform.md)).

### 3.9 Governance
- Gate Engine with three layers (automated → AI review → human), as in 01 §4.
- Separation of duties, two‑person rule for prod, approval routing by role.
- Time‑limited **waivers** with justification.
- **Governed changes to the factory itself:** new agent versions, prompts, model routes, tools, procedural memories and policies all go through gates.
- **Agent registry:** every agent version with owner, eval results, approval status; only approved versions can run in production pipelines.
- **Feedback Ledger:** every human gate action stored as a structured record (see §3.13). Append‑only in DynamoDB, copied to the audit store ([ADR-0009](../adr/0009-dynamodb-records-and-ledger.md)).
- **Immutable audit:** every decision, tool call and approval. S3 Object Lock + CloudTrail.
- **Evidence export** mapped to compliance controls.

### 3.10 Evaluation
**Gates vs evals**

| | Gates | Evals |
|---|---|---|
| Judge | The *work*: this spec, this code, this deploy | The *workers*: agent version, prompt, model, tool, memory rule |
| When | Every pipeline run | Before a factory change ships (offline), and continuously on real runs (online) |
| Acted on by | The project team | The platform team and agent owners |

(Testing the *product being built* is neither: that is the Test step in Build.)

**Starts in P1, small:** about 20 test cases that cover Define, Design and Build, run before any agent, prompt or model change ships. CI uses prepared answers. A person starts the evals with real models, because they cost money ([ADR-0012](../adr/0012-traces-and-evals-on-agentcore.md)). Canary and online evals come later ([roadmap](roadmap.md)). Built so far: 24 cases in `packages/sf_evals`, judged by exact rules, and `sf eval` to run them on a laptop ([guide](../guides/evals.md)).

**Flow**
```
change to the factory (prompt · agent version · model route · tool · procedural memory · policy)
   └─► OFFLINE EVAL: benchmark suite for the affected agents/stages ── fail ─► blocked
          └─ pass ─► Governance: agent registry approval
                       └─► CANARY: ~10% of runs (Orchestration routes by version)
                              └─► ONLINE EVAL on Observability signals
                                     └─► promote to 100% · or roll back automatically
```

| Element | Design |
|---|---|
| **Eval dataset** | Per agent and stage: (input snapshot, expected properties). Sources: curated tasks, **human override cases from the Feedback Ledger**, reroute cases (charged to the *upstream* agent), incidents. Stored versioned in object storage; tenant data stays in the tenant |
| **Scorers** | Deterministic (tests pass, schema valid, policy clean) first; rubric scoring by a judge model second; pairwise comparison against the current version |
| **Offline suites** | Run in CI on the `local` flavor (fake or real model) and before every release on `agentcore` |
| **Release rule** | No regression beyond tolerance on any blocking metric; cost increase within budget |
| **Canary rules** | Start at ~10% of runs; promote after N runs with first‑pass gate rate and override rate not worse than baseline; automatic rollback on breach |
| **Online metrics** | First‑pass gate rate, rework loops, reroutes caused, human override rate, cost per accepted output, by agent version |
| **AI reviewer calibration** | At every gate, compare the AI reviewer's verdict with the human's. Track agreement; when it drops, retune the rubric or prompt. Disagreements become dataset cases |
| **Triggers** | Any change listed above, new model versions, and a scheduled weekly run to catch drift |

**On AWS (`agentcore` flavor)**

| Part | AWS service |
|---|---|
| Eval dataset and results | **S3** (versioned); real cases exported from the Feedback Ledger in **DynamoDB** |
| Triggers | **EventBridge** (agent registry change events) + **EventBridge Scheduler** (weekly) |
| Offline eval runner | **Lambda durable function**: map over cases, one agent run per case in **AgentCore Runtime**, then score |
| Scoring | **AgentCore Evaluations** (built‑in and custom evaluators) + our deterministic checks; judge model on **Bedrock** |
| Approval | Agent registry in **DynamoDB** + human gate (org guardrail) |
| Canary routing | The pipeline orchestrator picks the agent version per run |
| Online evals | **AgentCore Evaluations** online configurations on live runs + **CloudWatch** metrics |
| Dashboards, alerts, rollback | **CloudWatch** dashboards and alarms → EventBridge → registry rollback |

AgentCore Evaluations is generally available and accepts agents without a known SDK. It judges quality from the prompts and replies in the traces, so only our test cases will contain those. The spike checks it in practice (Q14).

### 3.11 Observability & Cost
| Signal | Design |
|---|---|
| Traces | OpenTelemetry with GenAI semantic conventions; one trace per Work Item spanning API → durable execution → Runtime session → model calls → tool calls |
| Private by default | Traces hold names, timings, token counts, scores and results. They never hold prompts, answers, code, file paths, comments or error messages |
| Agent run replay | Full timeline: context manifest, model turns, tool calls, outputs |
| Metrics | Stage lead time, gate first‑pass rate, human wait time, rework loops, token usage, cache hit rate, tool error rate, DORA metrics |
| Logs | Structured, secrets redacted |
| Cost attribution | Every model call, Runtime session, tool call and build tagged `org/project/workitem/stage`; AWS cost allocation tags + CUR for infrastructure |
| Budgets | Per org, project and Work Item; soft alerts and hard stops enforced at the Model Gateway and Runtime launcher |
| Dashboards | CloudWatch GenAI observability + factory Console |

**Built so far (P1, local):**
- The pipeline uses the official OpenTelemetry plugin for the durable execution SDK. It keeps one trace per run, also across long waits, and replays add no extra steps.
- If a Work Item is stopped and started again, that is a new run with its own trace. `sf.work_item` is on every step, so the runs can be found together.
- Steps carry org, project, Work Item, stage, try, check results, review score and gate verdict. Model calls carry the task, model and tokens, with the GenAI names.
- `PrivateExporter` in `sf_core_sdk.telemetry` removes error messages and stack traces before anything is saved. **Every exporter must be wrapped in it**, also on AWS.
- A failing exporter never stops the pipeline.
- Each agent has an `invoke_agent` span with its model calls inside, and `session.id` is the Work Item. AgentCore Observability and Evaluations need both ([ADR-0012](../adr/0012-traces-and-evals-on-agentcore.md)).
- Locally, spans go to `traces.jsonl`, and `sf trace` shows them. With `--cloudwatch` they also go to CloudWatch, in batches, so a slow network doesn't slow the run. **Not yet checked on a real AWS account.**

**Not built yet:** metrics, cost in money, budgets, agent run replay and dashboards.

### 3.12 Events & Integration
- Every state change emits a platform event (list in 02 §5).
- **EventBridge** bus in the customer's account, so customers can add their own rules and targets.
- Inbound triggers: SCM webhooks, tracker updates, schedules, alerts, CVE feeds. How they become Work Items (correlation, triage, limits, confirmation): [10-intake-and-triggers.md](10-intake-and-triggers.md).

### 3.13 Human Feedback Loop (cross‑pillar)

**1. Capture.** Every human action at a gate creates a **Feedback Record**:

| Field | Example |
|---|---|
| Decision | `approve` · `request_changes` · `reject` · `reroute` · `take_over` · `decide` (answers an escalation) |
| Comments | Anchored to the artifact location (file and line, spec section, plan resource) |
| Category | requirement misunderstood · architecture · correctness · security · style · cost · test gap |
| Severity | blocking / non‑blocking |
| Reroute target | Stage to return to + reason; **root‑cause stage** for attribution |
| Human edits | The diff, if the reviewer took over |
| Context | Agent version, model, context manifest id, AI reviewer verdict at the same gate |
| Who | Reviewer identity and role |

**2. Store.**

| Layer | Holds | Role |
|---|---|---|
| Git | PR comments, takeover commits | Human‑readable history |
| **Feedback Ledger** (Governance, DynamoDB, append‑only) | The structured record | Source of truth for every later use |
| Audit store | Immutable copy | Compliance |
| Memory (derived) | Lessons pulled from feedback | Reuse by agents |
| Eval dataset (derived) | Override and reroute cases | Testing future agent versions |

Memory and eval data are *derived* from the Ledger and can always be traced back to it, or rebuilt from it.

**3. Use, at four horizons.**
- **This run:** `request_changes` becomes a structured rework task, injected by the Context Engine as top‑priority "gate feedback". `reroute` makes Orchestration send the Work Item back to the named stage. Downstream artifacts are marked **stale** and rebuilt. If anything was already deployed, the reroute creates a fix‑forward Work Item or a rollback; it never silently changes deployed state. `take_over` makes the human's diff the new artifact. `decide` becomes a fixed instruction for the next try ([01 §4](01-architecture.md)).
- **This Work Item:** decisions go into Work Item memory, so later stages don't repeat the mistake.
- **Project and org: the feedback ladder.** Repeated feedback moves down to cheaper, more reliable layers:
  ```
  1 comment ─► 2 memory ─► 3 approved rule ─► 4 rubric / convention ─► 5 automated check
   one-off     preference   procedural memory   AI reviewer rubric or      lint / scanner / Cedar rule
               or fact      (needs approval)    Stack Pack conventions     (gate Layer 1)
  ```
  The same correction about 3 times in a project → a rule is *proposed*; a human with the right role approves it. The same rule across projects → proposed as an org standard, rubric item or convention. If it can be checked mechanically → it becomes a deterministic check. **Goal: humans make each correction once.**
- **The factory itself:** overrides and reroutes become eval cases (§3.10); analytics show which agents and stages cause rework and why.

**4. Safeguards.** Only reviewers with the right role can create rules. Conflicting rules are flagged for a human. Unused or overridden rules expire. Every derived item can be edited or deleted. Secrets and personal data are redacted before anything becomes memory. Feedback stays within the customer's org and is never used for model training unless they opt in.

---

## 4. Provider interfaces (contract sketch)

All in the `sf_core_sdk` package ([ADR-0005](../adr/0005-python-core-language.md): Python `Protocol` classes). Every provider implements the same interface and passes a shared **conformance test suite**, so flavors behave the same.

```python
from typing import AsyncIterator, Protocol, Any

class RuntimeProvider(Protocol):
    async def start_session(self, spec: AgentRunSpec) -> SessionRef: ...      # image, env, limits, identity
    def invoke(self, session: SessionRef, inp: AgentInput) -> AsyncIterator[AgentEvent]: ...
    async def stop(self, session: SessionRef) -> None: ...

class Sandbox(Protocol):                                                       # built: runs generated tests
    isolated: bool
    def run_tests(self, code: Path, timeout_seconds: float) -> SandboxRun: ...

class ModelProvider(Protocol):
    def complete(self, req: ModelRequest, tags: CostTags) -> AsyncIterator[ModelEvent]: ...
    async def list_models(self) -> list[ModelInfo]: ...

class ToolGateway(Protocol):
    async def endpoint_for(self, run: AgentRunRef) -> McpEndpoint: ...         # one MCP endpoint per run
    async def register(self, tool: ToolDefinition) -> None: ...

class MemoryProvider(Protocol):
    async def append_event(self, scope: MemoryScope, event: MemoryEvent) -> None: ...
    async def search(self, scope: MemoryScope, query: str, k: int) -> list[MemoryRecord]: ...
    async def propose(self, scope: MemoryScope, record: MemoryRecord) -> ProposalId: ...  # governed write
    async def delete(self, scope: MemoryScope, record_id: str) -> None: ...

class RetrievalProvider(Protocol):                                             # postponed: only if evals show a need
    async def index(self, source: SourceRef) -> None: ...
    async def query(self, q: RetrievalQuery) -> list[RetrievedChunk]: ...

class RecordStore(Protocol):                                                   # DynamoDB
    async def get_work_item(self, org: OrgId, work_item: WorkItemId) -> WorkItemView: ...
    async def list_work_items(self, q: WorkItemQuery) -> Page[WorkItem]: ...
    async def list_inbox(self, org: OrgId, reviewer: ReviewerRef) -> Page[PendingApproval]: ...
    async def decide_gate(self, approval: Approval, record: FeedbackRecord) -> None: ...  # one transaction; fails if already decided

class LedgerStore(Protocol):                                                   # append-only: no update, no delete
    async def append(self, record: LedgerRecord) -> None: ...
    async def query(self, q: LedgerQuery) -> Page[LedgerRecord]: ...

class LockStore(Protocol):
    async def acquire(self, name: str, owner: str, ttl_seconds: int) -> Lease | None: ...
    async def release(self, lease: Lease) -> None: ...

class SlotStore(Protocol):                                                     # work queue, 13 §2
    async def request(self, req: SlotRequest) -> SlotRequestId: ...             # then wait for the callback
    async def grant(self, req: SlotRequestId) -> bool: ...                      # one transaction; false if over a limit
    async def heartbeat(self, slot: SlotRequestId) -> None: ...
    async def release(self, slot: SlotRequestId) -> None: ...

class IdentityProvider(Protocol):
    async def issue_run_credential(self, run: AgentRunRef, on_behalf_of: UserRef) -> RunCredential: ...
    async def get_outbound_token(self, run: AgentRunRef, connection: ConnectionRef) -> TokenHandle: ...

class PolicyEngine(Protocol):
    async def authorize(self, req: AuthzRequest) -> Decision: ...               # Cedar

# Telemetry has no interface of our own: a provider is an OpenTelemetry SpanExporter (3.11).

class EventBus(Protocol):
    async def publish(self, event: PlatformEvent) -> None: ...
```
All argument and result types are Pydantic models in `sf_core`. Providers live in separate packages (`sf_providers_agentcore`, `sf_providers_local`) and are discovered through Python entry points, so third parties can ship their own.

**Flavor config example:**
```yaml
platform:
  flavor: agentcore            # agentcore | local
  region: us-east-1
providers:                     # optional per-pillar overrides
  memory: agentcore            # or: dynamodb (our own service)
  runtime: agentcore           # or: docker (local only)
  models:
    default: bedrock
    fallback: none             # or: another Bedrock model
```

---

## 5. Build plan: AgentCore first

Phases are in the single roadmap: [roadmap.md](roadmap.md). In short: `local` + `agentcore` flavors in P1–P2 (all open source, Community on AWS).

**Guardrail for the plan:** no stage agent or Pack may import an AWS SDK directly; everything goes through Core interfaces. This keeps a later non‑AWS flavor a provider swap, not a rewrite.

---

## 6. Risks
| Risk | Mitigation |
|---|---|
| AgentCore limits (session length, image size, quotas, regions) don't fit coding workloads | Spike in P1 week 1; CodeBuild for heavy builds; split long work across sessions via the durable orchestrator |
| AgentCore features in preview or changing | Abstract behind interfaces; check docs each phase; per‑pillar override to our own provider |
| `local` drifts from AgentCore behaviour | Shared conformance suite in CI for both flavors |
| Cost of AgentCore + Bedrock at scale | Cost tags and budgets from P1; model routing to cheaper tiers; prompt caching |

## 7. Open decisions
1. ~~**AgentCore region**~~ → **Decided:** us-east-1 for the first deployment and the P1 spike; other regions via pre‑flight checks.
2. ~~**Retrieval store**~~ → **Decided:** none at first ([ADR-0010](../adr/0010-four-stages-and-simpler-platform.md)). If evals show a need, S3 Vectors is the first candidate.
3. ~~**Control plane compute**~~ → **Decided:** Lambda + API Gateway on AWS ([ADR-0008](../adr/0008-control-plane-lambda-api-gateway.md)).
4. ~~**Models outside Bedrock**~~ → **Decided:** Bedrock only for now, with any of its models ([ADR-0011](../adr/0011-any-model-through-bedrock.md)).
