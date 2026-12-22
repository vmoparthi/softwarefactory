# Documentation

New here? Start with the [project README](../README.md). Most design documents describe the target, not what is built. The [roadmap](design/roadmap.md) says what is built so far.

## Guides
| Document | What it covers |
|---|---|
| [First run](guides/first-run.md) | Setting up AWS, Docker and models for `sf new` |
| [Test the agents](guides/evals.md) | Running the test cases before and after you change a prompt or model |
| [AgentCore trial](guides/agentcore-trial.md) | Deploying the agents to your AWS account with CDK, and removing them |
| [Contributing](../CONTRIBUTING.md) | Setup, checks, rules and where things are |

## Overview
| Document | What it covers |
|---|---|
| [Architecture](design/01-architecture.md) | Stages, gates, gate modes, onboarding existing repos |
| [Diagrams](diagrams/README.md) | A picture of every part |
| [Roadmap](design/roadmap.md) | What is built, what is next, and phases P0–P4 |
| [Platform capabilities](design/02-platform-capabilities.md) | Everything the platform will offer |

## Design in detail
| Document | What it covers |
|---|---|
| [AWS deployment](design/03-aws-deployment-and-distribution.md) | How it installs and runs on AWS |
| [Platform Core](design/04-platform-core.md) | The 12 shared services and their providers |
| [Domain model](design/07-domain-model.md) | Entities, state machines, artifact schemas |
| [Stack Packs](design/09-stack-packs.md) | How tech stacks plug in, and the first pack (Python/FastAPI) |
| [Intake and triggers](design/10-intake-and-triggers.md) | Where requests come from, and how events become Work Items |
| [Code to build](design/11-code-to-build.md) | Branches, pull requests, approvals in GitHub, merge and build |
| [Solo users, database changes, app secrets](design/12-solo-migrations-secrets.md) | One-person teams, safe migrations, secrets agents never see |
| [Scaling](design/13-scaling.md) | What limits us, the work queue and the load test |

## Security and reviews
| Document | What it covers |
|---|---|
| [Threat model](design/06-security-threat-model.md) | Security of the factory itself |
| [Design review](design/05-design-review.md) | Known gaps and their status |
| [P1 gap designs](design/08-p1-gaps-design.md) | Concurrency, review fatigue, failure handling, several repos |

## Decisions and experiments
| Document | What it covers |
|---|---|
| [Decisions (ADRs)](adr/) | Why we chose what we chose |
| [AgentCore spike](spikes/spike-01-agentcore.md) | An experiment that tests risky assumptions about AgentCore |
