# Software Factory — Security Threat Model (v0.1 draft)

> Scope: the factory itself (control plane, Platform Core, agents, packs), in the `agentcore` flavor first; notes for `oss` and `local` where they differ. The threat model of the *apps the factory builds* is the Security stage's job (01 §3, stage 7).
>
> Related: [01](01-architecture.md) · [04 Platform Core](04-platform-core.md) · [05 review, gap B4](05-design-review.md)

## 1. Why the factory is a high‑value target
The factory holds, in one place: **write access to source code**, **the ability to change infrastructure**, **deploy rights to production**, **OAuth tokens** for SCM and trackers, and **the organisation's design knowledge**. Its workers are LLM agents that read untrusted text all day. Compromising the factory, or tricking one of its agents, could let an attacker put a backdoor into many products at once.

## 2. Assets

| Asset | Where | Impact if compromised |
|---|---|---|
| Customer source code and artifacts | Git, S3 | IP theft; backdoors in products |
| Cloud deploy credentials (STS roles) | Identity / STS | Takeover of customer environments |
| SCM / tracker OAuth tokens | Token vault | Repo tampering, data theft |
| Gate decisions and approvals | DynamoDB, audit store | Unreviewed changes reach production |
| Policies, agent definitions, prompts, procedural memory | Git, DynamoDB, Memory | Every future agent run behaves differently |
| Packs (Stack, Cloud, Tool, Agent) | Pack Registry | Supply‑chain compromise of every project using them |
| Model inputs and outputs | Bedrock, traces | Leakage of code and secrets |
| Audit log | S3 Object Lock | Loss of accountability and evidence |

## 3. Trust boundaries

```mermaid
flowchart LR
  subgraph U[Untrusted]
    Ext[Repo content, issues, PR comments, web pages, dependency code, pack sources, model output]
  end
  subgraph H[Humans - authenticated]
    Rev[Reviewers / approvers]
    Adm[Admins]
  end
  subgraph CP[Control plane - trusted]
    API[API] --> Orch[Orchestrator] --> Gate[Gate Engine]
    Pol[Policy engine]
    Ledger[(DynamoDB)]
  end
  subgraph EX[Execution - semi-trusted, assume compromised]
    Sess[Agent session / sandbox]
  end
  subgraph TG[Tool Gateway - enforcement point]
    GW[Gateway + Cedar]
  end
  subgraph TGT[Targets]
    SCM[SCM] 
    Cloud[Customer clouds]
  end
  Ext -.data only.-> Sess
  Rev & Adm --> API
  Orch --> Sess
  Sess -->|every action| GW --> SCM & Cloud
  GW --> Pol
```

**Design assumption:** treat every agent session as **potentially compromised** (by prompt injection or a bad model output). Safety must not depend on the agent behaving well. It depends on what the **Tool Gateway, Policy, Identity and Gates** allow.

## 4. Threats and mitigations

Likelihood/Impact: H/M/L. Pillar numbers refer to [04](04-platform-core.md).

| # | Threat | L / I | Mitigations | Pillars |
|---|---|---|---|---|
| T1 | **Prompt injection** via repo files, issues, PR comments, dependency READMEs or web pages makes an agent exfiltrate data or insert malicious code | H / H | Untrusted content marked as data in context; tool allow‑lists per stage; Cedar check on every tool call; egress allow‑list; all code changes pass gates with an independent AI reviewer + human; secrets never in context | 4, 5, 8, 9 |
| T2 | **Confused deputy:** agent uses tool credentials to do more than the requesting user may | M / H | Effective permission = agent ∩ delegating user ∩ stage policy; per‑run credentials; agents never see raw tokens | 7, 8 |
| T3 | **Secret exfiltration** via model output, commit content, logs or DNS/HTTP egress | M / H | Secrets injected only into tools, not prompts; redaction in traces and logs; secret scanning on every diff; egress allow‑list; no general internet from sessions | 2, 4, 11 |
| T4 | **Sandbox escape** or cross‑run contamination | L / H | microVM‑isolated sessions (`agentcore`); gVisor/Kata (`oss`); fresh session per run; no shared writable storage; `local` documented as not production‑safe | 2 |
| T5 | **Malicious or compromised pack** (Stack/Cloud/Tool/Agent) | M / H | Signed packs (cosign) with publisher identity; version pinning per project; private registry by default; pack review gate before install; tools from packs run with the pack's declared, reviewed permissions only | 4, 9 |
| T6 | **Memory poisoning:** injected "facts" or rules change future agent behaviour | M / H | Memories record their source; memories from untrusted content are never promoted automatically; procedural rules need human approval; conflict detection; easy delete | 6, 9 |
| T7 | **Approval bypass or spoofing:** forged approvals, self‑approval through an agent, approving via a compromised chat integration | M / H | Approvals only through authenticated channels and signed callbacks; the requester cannot approve their own prod change; agents have no approve permission at all; deploy tools require a gate token issued by the Gate Engine | 7, 9 |
| T8 | **Gate tampering:** changing gate policy, rubrics or agent versions to weaken checks | M / H | Policies, rubrics and agent definitions are code with their own gate; org guardrails cannot be weakened by lower levels; all changes audited | 8, 9 |
| T9 | **Over‑privileged deploy access** leads to wide damage after one mistake | M / H | Separate runner pools/roles per environment; prod roles assumable only after approval and only for that run; short‑lived credentials; IaC plan reviewed before apply | 7, 8 |
| T10 | **Supply chain of the built apps:** agents add malicious or typo‑squatted dependencies | M / H | SCA, licence and reputation checks on new dependencies; package mirror / allow‑list option; new dependencies called out in the review packet | 9 |
| T11 | **Tenant data leakage** across orgs (SaaS, multi‑org Enterprise) | L / H | Tenant id on every record and memory namespace; Cedar data‑access checks; per‑tenant encryption keys (Enterprise); isolation tests in the conformance suite | 6, 7, 8 |
| T12 | **Audit log tampering or loss** | L / H | S3 Object Lock (compliance mode); CloudTrail; audit writes outside the agent's permissions | 9 |
| T13 | **Cost / denial of wallet:** runaway agent loops or injected tasks burn budget | M / M | Budgets with hard stops at the Model Gateway and Runtime launcher; loop and stall detection; rate limits | 3, 11 |
| T14 | **Model output risk:** insecure code, hallucinated APIs, licence‑encumbered snippets | H / M | Tests, SAST, licence scanning, independent AI review, human review | 9, 10 |
| T15 | **Insider misuse** by an admin or approver | L / H | Separation of duties, two‑person rule for prod and policy changes, immutable audit, access reviews | 7, 9 |
| T16 | **Compromise of the control plane** (API, Console) through classic web attacks | M / H | WAF, authn on every endpoint, CSRF/XSS protection, dependency scanning of the factory itself, least‑privilege IAM for factory services, pen tests before Marketplace launch | — |

## 5. Security requirements for P1 (must be in the walking skeleton)
1. Every tool call goes through the Tool Gateway with a Cedar decision; **no direct credentials in sessions**.
2. Fresh isolated session per agent run; egress allow‑list on.
3. Untrusted content tagging in the Context Engine.
4. Agents have **no permission to approve gates** or edit policies, rubrics or agent definitions.
5. Gate tokens required for any write to protected branches.
6. Secret scanning on every diff; redaction in traces.
7. Budgets with hard stops.
8. Append‑only audit for tool calls and gate decisions.

## 6. Residual risks and open items
- Prompt injection cannot be fully prevented; the design limits its *blast radius*. Track injection attempts as a metric and red‑team agents every release.
- Model provider data handling: document Bedrock data handling for customers; the Anthropic API fallback is off by default in Enterprise (pending decision in 04 §7).
- Plan a **red‑team exercise** and external **pen test** before the Marketplace launch (P3).
- Compliance of the factory itself (SOC 2 for our SaaS) is a P4 item.
