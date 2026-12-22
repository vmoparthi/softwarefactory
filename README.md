# Software Factory

[![CI](https://github.com/vmoparthi/softwarefactory/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/vmoparthi/softwarefactory/actions/workflows/ci.yml)
[![Licence: Apache 2.0](https://img.shields.io/badge/licence-Apache_2.0-blue.svg)](LICENSE)

**AI agents build your software in stages. You approve each stage before the next one starts.**

You describe what you want. Agents write the requirements, the design, and then the code and tests. After each stage, automatic checks run, a separate AI reviewer scores the work, and you decide: approve it, ask for changes, or send it back to an earlier stage.

> **Early development. Not ready for real projects.** The first three stages work on a laptop, for small Python projects. The connection to real AI models is new and has only been tested with prepared replies. See [what works today](#what-works-today).

## Architecture

This is the goal: a platform you install in your own AWS account. **It isn't built yet.** Today, the first three stages run [on your computer](#what-runs-on-your-computer-today).

![Target architecture: Software Factory on AWS, with 12 numbered steps that are explained below](docs/diagrams/aws-architecture.svg)

**A request comes in**

1. **You ask for something,** in the web Console or in a GitHub issue.
2. **API Gateway receives it.** Requests from the Console and from GitHub all enter here.
3. **AWS Lambda turns it into a Work Item,** the record that follows your request from start to finish. DynamoDB stores it, and EventBridge starts the work.

**Each stage does its work**

4. **The orchestrator runs the four stages in order:** Define, Design, Build and Ship. It is a Lambda durable function, so it can wait days for an answer without losing its place. Steps 5 to 9 repeat for every stage.
5. **The Context Engine collects what the agent needs:** the approved documents, a map of the code and lessons from past work.
6. **The agent does the work** in AgentCore Runtime, isolated from other runs. It uses the Amazon Bedrock model you chose. It reaches tools only through AgentCore Gateway, so it never sees passwords or tokens.

**Each stage passes a gate**

7. **Automatic checks run first,** such as tests and security scans. If one fails, the agent tries again.
8. **An AI reviewer scores the work.** It is a separate agent that didn't write it.
9. **You decide.** Approve, and the next stage starts. Ask for changes, and the work goes back to the agent with your comments.

**The app goes live**

10. **Ship packages and deploys the app** after its code is merged. It goes to staging first, and to production when you approve.

**Always in the background**

11. **Shared services support every stage:** memory of past work and feedback, files and the audit log, traces and costs, and encryption keys.
12. **Evals test the agents themselves.** A new prompt or model must do well on test cases before it is used, and is rolled back if results get worse.

Each part has [its own diagram](docs/diagrams/README.md).

## Quick start

Try the demo with no accounts and no costs. A fake AI model gives prepared answers, so you can see how the stages and approvals work.

You need Git 2.41+, Python 3.12+ and [uv](https://docs.astral.sh/uv/getting-started/installation/).

```bash
git clone https://github.com/vmoparthi/softwarefactory.git
cd softwarefactory
uv sync --all-packages
uv run sf demo
```

The demo builds a small word counting library in a new temporary folder. It stops at each stage and asks for your answer. To approve everything automatically, add `--yes`.

At the end, it prints where the project is, and a command that shows every step. Run that command with `uv run` in front. Part of its output:

```text
Build, try 1
  work          0.2 s   1 model call (1110 tokens in, 455 out)
  checks        0.6 s   8 passed
  review        0.0 s   score 0.93, 1 model call (1566 tokens in, 8 out)
  gate          0.0 s   a person decides
  person        0.1 s   approve
  merge         0.1 s
```

### In your browser

The Console shows the same demo as a web page, where you read the work and approve it. It also needs [Node.js](https://nodejs.org/) 22 or newer. Build the pages once:

```bash
cd console
npm ci
npm run build
cd ..
```

Then start it:

```bash
uv run sf console
```

![The Console: the Define stage of a project needs your approval](docs/images/console.jpg)

It runs on your computer only, and nobody can use it without the key in the link that it prints. Several projects can run at the same time. If you stop the Console, unfinished work has to start again.

## Build something with real AI models

`sf new` builds a small Python project from your own request, using models in Amazon Bedrock. You choose the models. **AWS charges your account for them.**

You also need [Docker](https://docs.docker.com/get-started/get-docker/) and an AWS account. Follow the [first run guide](docs/guides/first-run.md) to set up a budget alert, sign in and choose models. Then run:

```bash
uv run sf new "A small library that turns text into a URL slug"
```

Or use the Console, with `uv run sf console --models models.yaml`.

- **Limits:** projects can use only Python's standard library and pytest. A run stops making model calls when it reaches your token limit.
- **Safety:** the generated tests run in a Docker sandbox with no network and no access to your files.
- **Privacy:** your request, the documents and the code go to Amazon Bedrock in your AWS account. Records of the run stay on your computer. With `--cloudwatch`, timings, token counts and results also go to your AWS account.

## How it works

| Stage | What the agents do | What you approve |
|---|---|---|
| **Define** | Clarify the request and write the requirements | What will be built |
| **Design** | Plan the architecture and the tasks | How it will be built |
| **Build** | Write the code and tests | The code, before it is merged |
| **Ship** (planned) | Package the app and deploy it to staging | The production release |

Every stage ends at a **gate** with three steps:

1. **Automatic checks**, such as running the tests.
2. **An AI reviewer** that didn't do the work.
3. **You.** Your comments go back to the agent, which tries again.

![The loop every stage runs: an agent works, automatic checks and an AI reviewer look at the result, and a person decides](docs/diagrams/gate-loop.svg)

## What works today

| Feature | Status |
|---|---|
| Define, Design and Build stages with gates | Works on a laptop |
| Web Console to follow and approve the work | New. Works on a laptop, for one person |
| Docker sandbox for generated tests | Works |
| A record of every step, with time and tokens | Works |
| The same record in Amazon CloudWatch (AgentCore Observability) | New, not yet tested on a real AWS account |
| Any Amazon Bedrock text model that accepts system prompts | New, not yet tested with real models |
| 24 test cases that measure how well the agents do ([evals guide](docs/guides/evals.md)) | New, not yet run with real models |
| GitHub pull requests | Planned |
| Two of the agents in your own AWS account ([trial guide](docs/guides/agentcore-trial.md)) | New, not yet deployed to a real AWS account |
| The whole factory in your own AWS account | Designed, not built |
| Ship stage, existing repos, other languages and clouds | Designed, not built |
| Single sign-on, multiple teams, compliance | Designed, not built. Will be open source too |

The [roadmap](docs/design/roadmap.md) has the details and the order.

## What runs on your computer today

Everything runs on your computer. `sf new` calls Amazon Bedrock, and `--cloudwatch` sends traces to Amazon CloudWatch. Nothing else leaves it.

![What runs today on a laptop: the pipeline runs the stage agents with a fake AI model or Amazon Bedrock, tests run in a Docker sandbox, the Gate Engine decides, and approved code is merged in a local Git repo](docs/diagrams/runs-today.svg)

## Documentation

- **Use it:** [first run guide](docs/guides/first-run.md)
- **Understand it:** [architecture](docs/design/01-architecture.md) and [diagrams](docs/diagrams/README.md)
- **Follow the plan:** [roadmap](docs/design/roadmap.md) and [decisions](docs/adr/)
- **Everything else:** [all documentation](docs/README.md)

## Contributing

Help is welcome. [CONTRIBUTING](CONTRIBUTING.md) explains the setup, the checks and where things are. For questions, bugs and ideas, [open an issue](https://github.com/vmoparthi/softwarefactory/issues).

## Licence

[Apache License 2.0](LICENSE)
