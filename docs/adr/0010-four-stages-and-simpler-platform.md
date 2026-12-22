# ADR-0010: Four stages, and a simpler platform

- **Status:** Proposed (accepted when the pull request that adds it is merged)
- **Date:** 2026-12-21
- **Updates:** [ADR-0002](0002-agentcore-first-provider-flavors.md) and [ADR-0006](0006-community-first-fully-open-source.md) (`oss` flavor paused, S3 Vectors postponed), [ADR-0005](0005-python-core-language.md) (no OPA)

## Context
The pipeline had 12 stages, each ending at a gate. Most of them were kinds of work, not points where a person has something new to decide. Testing, Security and Review already shared one pull request and one approval. Every extra stage also adds a handoff, a context rebuild and more orchestration code.

The rest of the design had also collected parts that the first release doesn't need.

## Decision

### 1. Four stages

| Stage | Replaces | A person approves |
|---|---|---|
| **1. Define** | Intake, Requirements | What we'll build, and how we'll know it's done |
| **2. Design** | Design, Planning | How we'll build it, with tasks and cost |
| **3. Build** | Implementation, Testing, Security, Review | One pull request |
| **4. Ship** | Build and package, Infrastructure, Deploy | The production release |

- Old stages become **steps** inside a stage. Each step keeps its own agent, tools, model and checks.
- **Operate** is not a stage. It runs all the time and sends new requests to intake.
- Pipelines can start later or stop earlier. A hotfix starts at Build. A library publishes a package instead of deploying.

### 2. What doesn't get weaker
- Tests, security scans and the independent AI reviewer always run. No profile can turn them off.
- The full set of checks must be green on the exact commit that merges. Partial re-runs are only for quick feedback.
- Risky code, destructive data changes and risky infrastructure changes need extra approval.
- Tools and cloud access are granted **per step**, so a coder still can't reach cloud credentials.

### 3. One policy language
**Cedar** decides who may call which tool or read which data. OPA is dropped:
- **Gate rules** are a fixed set of conditions in our Python Gate Engine. Projects and packs configure them in YAML. They can't add code to the Gate Engine.
- **Infrastructure rules** run in the infrastructure scanner, on the plan. Checkov is the first choice. Packs add rules in its YAML format.

### 4. Other changes

| Part | Change | Come back to it when |
|---|---|---|
| Parallel coder agents | One coder per Work Item by default. Parallel only for large work, from P2 | — |
| Component leases | Removed. The merge queue catches conflicts between Work Items | Work Items often conflict in the merge queue |
| S3 Vectors | Postponed. Agents get linked documents and a repo map, and search the code themselves | Evals show agents missing relevant code |
| WebSocket for the Console | Postponed. The Console refreshes every few seconds | People need faster updates |
| `oss` (non-AWS) flavor | Paused. The provider interfaces stay | There is real demand to run outside AWS |
| Evals | **Moved earlier.** About 20 test cases in P1 | — |

## Consequences
- ✅ Four approvals for a full Work Item, and two for a hotfix.
- ✅ Fewer handoffs, so less waiting and lower model cost.
- ✅ One policy language and fewer services in P1.
- ⚠️ **Packaging and routine infrastructure changes no longer get their own approval.** Infrastructure code is reviewed in the pull request, the plan is checked, and both appear in the release approval. Anything that deletes or replaces resources, widens access or exceeds the cost limit still stops for a person.
- ⚠️ Build is a large stage. Its steps report separately, so people can see which one failed.
- ⚠️ Without vector search, agents may miss code in very large repos. Evals measure this.
- ⚠️ There is no way to run in production outside AWS until the `oss` flavor resumes.
