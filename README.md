# Software Factory

**Open source platform where AI agents build software step by step, and people approve every stage.**

You describe an idea or point it at an existing repo. Agents work through four stages: **Define, Design, Build and Ship**. Each stage ends at a **gate**: automated checks, then an independent AI reviewer, then a human who approves, asks for changes, or sends the work back. The factory learns from that feedback.

```
idea ─► Define ─► Design ─► Build ─► Ship ─► running app
         gate      gate     gate     gate        │
          ▲                                      │
          └────── alerts and new requests ───────┘

gate = automated checks → AI reviewer → human approval
```

| Stage | What agents do | What you approve |
|---|---|---|
| **Define** | Clarify the request, write requirements | What will be built |
| **Design** | Architecture, API, task plan, cost | How it will be built |
| **Build** | Code, tests, security scans, independent review | One pull request |
| **Ship** | Package, set up infrastructure, deploy to staging | The production release |

> **Status: early P1, not ready for real projects.** Define, Design and Build run on a laptop with a **fake AI model** whose answers are prepared. `sf new` uses real models in Amazon Bedrock, but it is new and not measured yet. There is no GitHub connection or AWS deployment yet, and Ship isn't built. The full design is in [`docs/`](docs/).

## Try it
You need Git 2.41+, Python 3.12+ and [uv](https://docs.astral.sh/uv/). No AWS account or API key.

```bash
uv sync --all-packages
```

```bash
uv run sf demo
```

You approve each stage in the terminal. The demo creates a tiny Python project in a new temporary folder and merges it to that project's `main`. Add `--yes` to approve everything.

The demo runs the project's tests directly on your computer. That is fine here, because the code is prepared. If you have [Docker](https://docs.docker.com/get-started/get-docker/), add `--docker` to run them in a sandbox with no network and no access to your files.

**With real AI models:** you need Docker, an AWS sign-in on your computer, and access to the models in Amazon Bedrock. You can use any Bedrock text model that accepts system prompts. The [first run guide](docs/guides/first-run.md) explains the setup, step by step. Then run:

```bash
uv run sf new "A small library that turns text into a URL slug"
```

Your request and the code go to the models you chose, and AWS charges your account. A run stops at the token limit in `models.yaml`. For now, projects are limited to Python without extra packages.

To see what happened in a run, use the folder the command printed:

```bash
uv run sf trace <folder>
```

It lists every step with its time, tokens and result, and how long the run waited for a person. The data is in OpenTelemetry format in `traces.jsonl`. It holds no prompts, code, comments or error messages.

**Want to help?** See [CONTRIBUTING](CONTRIBUTING.md).

## Key ideas
- **Any project, any cloud.** Stack Packs teach the factory a tech stack; Cloud Packs teach it a deployment target. A generic fallback pack covers everything else.
- **Humans stay accountable.** Human approval at every gate by default; looser gate modes are opt‑in and governed.
- **Runs in your AWS account.** Reference deployment uses Amazon Bedrock AgentCore, Bedrock (any model), Lambda, API Gateway, DynamoDB and S3. Your code and data stay with you. Running outside AWS is possible later, but not planned yet.
- **Enterprise features included.** SSO, multi‑tenancy, guardrails and compliance are part of the open source edition.
- **Python** core, Lambda durable functions for pipelines, Cedar for access policy, MCP for agent tools.

## Architecture today
This is what `sf demo` and `sf new` run. With `sf demo` everything stays on your computer. `sf new` also calls models in Amazon Bedrock.

![What runs today on a laptop: you start sf demo or sf new, the pipeline runs the stage agents with a fake AI model or Amazon Bedrock, tests run in a Docker sandbox, the Gate Engine decides, records go to SQLite, and approved code is merged in a local Git repo](docs/diagrams/runs-today.svg)

Editable source: [runs-today.drawio](docs/diagrams/runs-today.drawio)

## Target architecture on AWS
This is the design we are building towards. It isn't built yet.

![Software Factory on AWS](docs/diagrams/aws-architecture.svg)

Editable source: [aws-architecture.drawio](docs/diagrams/aws-architecture.drawio)

## How each stage works
![The loop every stage runs](docs/diagrams/gate-loop.svg)

Editable source: [gate-loop.drawio](docs/diagrams/gate-loop.drawio)

**Every box has its own diagram:** see [all diagrams](docs/diagrams/README.md).

## Documentation
| Doc | What it covers |
|---|---|
| [First run guide](docs/guides/first-run.md) | Setting up AWS, Docker and models for `sf new` |
| [Architecture](docs/design/01-architecture.md) | Stages, gates, gate modes, onboarding existing repos |
| [Platform capabilities](docs/design/02-platform-capabilities.md) | Everything the platform offers |
| [AWS deployment](docs/design/03-aws-deployment-and-distribution.md) | How it installs and runs on AWS |
| [Platform Core](docs/design/04-platform-core.md) | The 12 shared services and their providers |
| [Design review](docs/design/05-design-review.md) | Known gaps and their status |
| [Threat model](docs/design/06-security-threat-model.md) | Security of the factory itself |
| [Domain model](docs/design/07-domain-model.md) | Entities, state machines, artifact schemas |
| [P1 gap designs](docs/design/08-p1-gaps-design.md) | Concurrency, review fatigue, failure handling, multi‑repo |
| [Stack Packs](docs/design/09-stack-packs.md) | How stacks plug in; the first pack (Python/FastAPI) |
| [Intake and triggers](docs/design/10-intake-and-triggers.md) | Where ideas come from; how events become Work Items |
| [Code to build](docs/design/11-code-to-build.md) | Branches, pull requests, approvals in GitHub, merge and build |
| [Solo users, database changes, app secrets](docs/design/12-solo-migrations-secrets.md) | One‑person teams, safe migrations, secrets agents never see |
| [Scaling](docs/design/13-scaling.md) | What limits us, the work queue, and the load test |
| [Roadmap](docs/design/roadmap.md) | Phases P0–P4 |
| [Decisions (ADRs)](docs/adr/) | Why we chose what we chose |
| [Spikes](docs/spikes/) | Experiments that test risky assumptions (first: AgentCore) |

## Licence
[Apache License 2.0](LICENSE)
