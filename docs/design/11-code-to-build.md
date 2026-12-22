# Software Factory — From Code to Build: Branches, Pull Requests and Builds (v0.1 draft)

> Covers stages 5–9 (Implementation → Testing → Security → Code Review → Build & Package) on GitHub. Related: [01 stages and gates](01-architecture.md) · [04 Tools, Identity, Policy](04-platform-core.md) · [07 domain model](07-domain-model.md) · [08 concurrency](08-p1-gaps-design.md) · [09 Stack Packs](09-stack-packs.md)

## 1. Summary
- Agents work on **branches**, never on `main`.
- Each Work Item produces **one pull request**. The PR is the review packet, and its checks show every gate.
- Stages 5–8 all work on **the same PR**. People approve **in GitHub**, normally **once**, after the automatic checks of Implementation, Testing and Security pass.
- Only an approved, gated PR can merge, through a **merge queue**.
- **Build** runs on the merged commit: CodeBuild → image + SBOM + signature → ECR → scan.

```mermaid
sequenceDiagram
  participant C as Coder agents<br/>(AgentCore sessions)
  participant G as AgentCore Gateway<br/>+ Cedar + Identity
  participant GH as GitHub
  participant CR as Check runner<br/>(CodeBuild or customer CI)
  participant F as Factory<br/>(durable functions + Gate Engine)
  participant H as Person
  participant B as Build<br/>(CodeBuild → ECR)

  C->>G: push wi/<id>/t-n (token never seen by agent)
  G->>GH: push allowed only to wi/*
  F->>GH: merge tasks into wi/<id>, open PR → main
  GH->>CR: run checks
  CR-->>GH: lint, types, tests, scans (check results)
  F->>GH: gate checks + AI review comments
  H->>GH: Approve / Request changes
  GH-->>F: webhook → callback → Feedback Ledger
  F->>GH: merge via merge queue (gate token)
  GH-->>F: merged commit SHA
  F->>B: build, SBOM, sign, push, scan
  B-->>F: build.artifact (image digest, SBOM, provenance)
```

---

## 2. Branches

```
main                                   protected; only the factory GitHub App merges, via merge queue
 └─ wi/<work-item-id>                  Work Item branch; the PR comes from here
     ├─ wi/<id>/t-1, t-2, …            one per coder task (parallel work, 08 §1.1)
     ├─ wi/<id>/integration            hotspot files (lockfiles, migrations, registries)
     └─ wi/<id>/rework-<n>             optional, for large rework; merged back into wi/<id>
```
- Coder agents commit **work in progress** frequently, so a crashed session resumes from the last commit (08 §4).
- Commits carry trailers linking them to the Work Item and task: `Work-Item: <id>`, `Task: t-2`, `Agent: coder@1.4`.
- Branches are deleted after merge; history stays in the PR.

## 3. Pushing: what agents can and cannot do
Agents use git tools exposed through **AgentCore Gateway**. The GitHub credential (a GitHub App installation token) lives in **AgentCore Identity**; the Gateway injects it, so the agent never sees it.

**Cedar policy (excerpt):**
```cedar
// Coder agents may push only to their own Work Item's branches
permit (principal in Role::"coder", action == Action::"git_push", resource)
when { resource.branch like "wi/*" && resource.branch like context.work_item_prefix };

// Nobody but the factory merge step may write to main, and only with a gate token
forbid (principal, action == Action::"git_push", resource)
when { resource.branch == "main" };

permit (principal == Service::"merge-step", action == Action::"merge_pr", resource)
when { context.gate_token.valid && context.gate_token.pr == resource.pr };
```
Other denied actions for agents: force‑push, deleting branches they don't own, changing branch protection, approving PRs, editing workflow files under `.github/workflows/` (unless the Work Item is explicitly about CI and policy allows it).

## 4. The pull request
Opened by the factory **GitHub App** when the merge step has combined all task branches into `wi/<id>` and the Implementation agent's own checks pass.

**PR description = review packet** (08 §3.2):
1. Summary (5 lines), linked stories and acceptance criteria
2. Risk score and why
3. What the AI reviewer flagged and what it found fine
4. "Look here first" (3–5 locations)
5. New dependencies, migrations, contract changes (flagged)
6. Links: Work Item, design, trace, cost so far

**Labels:** `factory`, Work Item type, risk level, `generic-pack` when the fallback pack is used.

## 5. Checks on the PR
The agent's own runs inside its sandbox are for fast feedback. **The checks on the PR are the official evidence** the gates use.

| Project | Who runs the checks | How the factory reads them |
|---|---|---|
| **New (greenfield)** | **Factory check runner:** a CodeBuild project per installation, running the Stack Pack commands in the Stack Pack image | Posts results as GitHub **check runs** |
| **Existing (brownfield)** | **Customer's own CI** (GitHub Actions, Jenkins, etc.), unchanged | Reads check runs/statuses via the GitHub App; maps them to gate checks in the project overlay |
| **Either** | Factory **gate checks**: one check run per gate, e.g. `softwarefactory/gate-implementation`, `…/gate-testing`, `…/gate-security`, `…/gate-review` | Written by the Gate Engine |

A gate check is **green** when that gate's Layer 1 checks and AI review pass, **pending** while waiting, and **red** with a summary when rework is needed.

**Flaky tests:** a failed test that passes on one automatic re‑run is marked *flaky* (visible in the check summary and tracked as a metric), not silently ignored.

## 6. Mapping gates to human approvals in GitHub
Stages 5–8 share one PR. Asking a person to approve the same PR four times would cause review fatigue, so the default groups them:

| Gate | Default human approval | Shown as |
|---|---|---|
| Implementation (5) | **Grouped** into the PR approval | Check `gate-implementation` |
| Testing (6) | **Grouped** into the PR approval | Check `gate-testing` |
| Security (7) | **Grouped**, unless a security trigger fires (below) | Check `gate-security` |
| Code Review (8) | **The PR approval itself** | GitHub review "Approve" + check `gate-review` |

**How it works**
1. The factory requests a human review **only once** gates 5–7 are green (or have no blocking findings), so the person reviews a complete, tested, scanned change.
2. **One GitHub approval** from a code owner passes the grouped gates and the Code Review gate together. The Feedback Ledger records one decision covering all four gates, with the mode `human_approval`.
3. **Extra approvals required by policy** are requested as additional GitHub reviewers:
   - a **security reviewer** when the change touches `auth/**`, `payments/**`, `crypto/**`, adds dependencies with known issues, or the Security gate has non‑blocking high findings
   - a **second approver** for high‑risk changes
   - a **DBA / data owner** for migrations
4. **Request changes** at any point sends the comments to the agent of the stage they concern (by category and location). New commits land on the same PR; affected gate checks re‑run; the person is re‑requested when green again.
5. **Reroute** (e.g. "this is a design problem") is done with a PR comment command `/factory reroute design "<reason>"` or in the Console; the PR is closed with a link to the rerouted Work Item.

**Policy**
```yaml
pr_gates:
  group: [implementation, testing, security, review]
  request_human_review_when: [implementation, testing, security]   # all green
  approvals:
    default: { count: 1, from: codeowners }
    extra:
      - when: { touches: [auth/**, payments/**, crypto/**] }
        require: { role: security-reviewer }
      - when: { risk_score_gte: high }
        require: { count: 2 }
      - when: { migration: true }
        require: { role: data-owner }
  allow_self_approval: false        # the requester cannot be the only approver (true in the solo profile, 12 §1)
```
Org guardrails can switch grouping off (one approval per gate) for regulated projects.

## 7. Merging
**Branch protection on `main`** (set up by onboarding, checked by pre‑flight):
- Require PRs; no direct pushes; no force‑push.
- Required checks: `softwarefactory/gate-review` (which only turns green after all grouped gates pass **and** the required human approvals exist) plus the project's own required checks.
- Required approvals: per policy (default 1, code owners).
- **Merge queue** enabled; only the factory GitHub App (and optionally admins) can merge.

**Merge step**
1. The Gate Engine issues a short‑lived **gate token** for the PR.
2. The merge step adds the PR to the **merge queue**; checks re‑run against the latest `main`.
3. On success GitHub merges (squash by default, keeping the Work Item trailers); the merged commit SHA is recorded on `code.change`.
4. If the queue run fails because `main` moved, the factory rebases and re‑runs; a non‑trivial conflict re‑opens the Implementation gate (08 §1.2).

Multi‑repo Work Items use a **change set**: all PRs must be approved and green before any merges, in dependency order (08 §5.3).

## 8. Build (stage 9)
Triggered by the merge event for the Work Item's commit SHA.

| Step | Service |
|---|---|
| Build the image (Dockerfile from the Stack Pack template) | **CodeBuild** (BuildKit); agents never run Docker themselves |
| Generate SBOM | Syft (or equivalent) in the build |
| Sign image and attach provenance | cosign, keys in **KMS** (or AWS Signer) |
| Push | **ECR** (immutable tags: `<sha>`; plus Work Item tag) |
| Scan | **ECR image scanning** (Amazon Inspector) |
| Record | `build.artifact`: image digest, SBOM, provenance, scan result → DynamoDB + S3 |

**Build gate (Layer 1):** build succeeded, image signed, no critical vulnerabilities (policy may allow time‑limited waivers). In the default mode a person approves the Build gate; for low‑risk projects this is a typical candidate for `human_on_exception` once eval data supports it.

The Build agent (fast model) is only involved when something fails: it reads the logs, explains the failure in the gate packet, and proposes or makes the fix through a new Work Item commit.

## 9. Where it runs in each flavor
| Part | `agentcore` (AWS) | `local` | `oss` |
|---|---|---|---|
| Agent sessions | AgentCore Runtime | Docker | k8s + gVisor |
| Git tools and token | AgentCore Gateway + Identity | Our MCP gateway + file vault | Our MCP gateway + OpenBao |
| Check runner | CodeBuild | Docker on the laptop | k8s Jobs |
| Image build | CodeBuild → ECR | Local BuildKit → local registry | BuildKit Jobs → any OCI registry |
| Signing keys | KMS / AWS Signer | Local key (dev only) | KMS‑compatible or OpenBao |
| SCM | GitHub (P1); GitLab, Bitbucket later | Same | Same |

## 10. Security notes
- GitHub App with **least privilege**: contents (read/write on `wi/*` via policy), pull requests, checks, statuses; no admin rights.
- Agents never hold tokens; every push, PR and merge is a policy‑checked tool call with an audit record (06 T2, T3, T7).
- Agents can't change branch protection or CI workflows without an explicit, gated Work Item.
- Approvals count only from authenticated GitHub reviews by people with the right role; reviews by the requester alone don't count.
- Signed images + provenance let Deploy verify that it ships exactly what was reviewed.

## 11. Roadmap
| Phase | Capabilities |
|---|---|
| **P1** | Branch model; push via Gateway with Cedar; PR with review packet; checks run by the factory runner; gate checks; one grouped human approval; merge via the GitHub App (merge queue optional) |
| **P2** | Build stage (CodeBuild, SBOM, signing, ECR, scanning); merge queue required; customer CI integration (brownfield); extra approvals by policy; `/factory` PR commands; change sets |
| **P3** | GitLab/Bitbucket; per‑gate approvals switch for regulated projects; flaky‑test management |
