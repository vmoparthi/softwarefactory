# Software Factory

[![CI](https://github.com/vmoparthi/softwarefactory/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/vmoparthi/softwarefactory/actions/workflows/ci.yml)
[![Licence: Apache 2.0](https://img.shields.io/badge/licence-Apache_2.0-blue.svg)](LICENSE)

**AI agents build your software in stages. You approve each stage before the next one starts.**

You describe what you want. Agents write the requirements, the design, and then the code and tests. After each stage, automatic checks run, a separate AI reviewer scores the work, and you decide: approve it, ask for changes, or send it back to an earlier stage.

> **Early development. Not ready for real projects.** The first three stages work on a laptop, for small Python projects. The connection to real AI models is new and has only been tested with prepared replies. See [what works today](#what-works-today).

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

## Build something with real AI models

`sf new` builds a small Python project from your own request, using models in Amazon Bedrock. You choose the models. **AWS charges your account for them.**

You also need [Docker](https://docs.docker.com/get-started/get-docker/) and an AWS account. Follow the [first run guide](docs/guides/first-run.md) to set up a budget alert, sign in and choose models. Then run:

```bash
uv run sf new "A small library that turns text into a URL slug"
```

- **Limits:** projects can use only Python's standard library and pytest. A run stops making model calls when it reaches your token limit.
- **Safety:** the generated tests run in a Docker sandbox with no network and no access to your files.
- **Privacy:** your request, the documents and the code go to Amazon Bedrock in your AWS account. Records of the run stay on your computer. With `--cloudwatch`, timings, token counts and results also go to your AWS account.

## How it works

| Stage | What the agents do | What you approve |
|---|---|---|
| **1. Define** | Clarify the request and write the requirements | What will be built |
| **2. Design** | Plan the architecture and the tasks | How it will be built |
| **3. Build** | Write the code and tests | The code, before it is merged |
| **4. Ship** (planned) | Package the app and deploy it to staging | The production release |

Every stage ends at a **gate** with three steps:

1. **Automatic checks**, such as running the tests.
2. **An AI reviewer** that didn't do the work.
3. **You.** Your comments go back to the agent, which tries again.

![The loop every stage runs: an agent works, automatic checks and an AI reviewer look at the result, and a person decides](docs/diagrams/gate-loop.svg)

## What works today

| Feature | Status |
|---|---|
| Define, Design and Build stages with gates | Works on a laptop |
| Docker sandbox for generated tests | Works |
| A record of every step, with time and tokens | Works |
| The same record in Amazon CloudWatch (AgentCore Observability) | New, not yet tested on a real AWS account |
| Any Amazon Bedrock text model that accepts system prompts | New, not yet tested with real models |
| Tests that measure how well the agents do (evals) | Next |
| GitHub pull requests | Planned |
| Running in your own AWS account | Designed, not built |
| Ship stage, existing repos, other languages and clouds | Designed, not built |
| Single sign-on, multiple teams, compliance | Designed, not built. Will be open source too |

The [roadmap](docs/design/roadmap.md) has the details and the order.

## Architecture

**The goal** is a platform you install in your own AWS account. This is the design we are building towards. It isn't built yet.

![Target architecture: Software Factory on AWS](docs/diagrams/aws-architecture.svg)

Each part has [its own diagram](docs/diagrams/README.md).

**Today,** everything runs on your computer. `sf new` calls Amazon Bedrock, and `--cloudwatch` sends traces to Amazon CloudWatch. Nothing else leaves it.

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
