# Contributing

Thank you for helping. The project is at an early stage, so please open an issue before a large change.

## Set up
You need Git 2.41+, Python 3.12+ and [uv](https://docs.astral.sh/uv/). Docker is optional: without it, the sandbox tests are skipped on your computer and still run on GitHub.

```bash
uv sync --all-packages
```

## Check your change
GitHub runs the same checks on every pull request, with Python 3.12 and 3.14.

```bash
uv run ruff check .
```

```bash
uv run ruff format --check .
```

```bash
uv run pyright
```

```bash
uv run pytest -n auto
```

For a change in `console`, also run these there, with Node.js 22 or newer:

```bash
npm ci
```

```bash
npm test
```

```bash
npm run build
```

After a change to the API, run `npm run api` there. It updates the types that the pages use. To see changes at once, start `sf console` and `npm run dev`, and add the `#key=...` part of the printed link to the address of the dev server.

## Rules
- **Work on a branch** and open a pull request to `main`.
- **Tests come with the change.** They must not call real models or AWS.
- **No AWS SDK outside `packages/sf_providers_agentcore`.** Everything else uses the interfaces in `sf_core_sdk` ([ADR-0002](docs/adr/0002-agentcore-first-provider-flavors.md)).
- **A changed prompt needs an eval run** with real models, before and after ([guide](docs/guides/evals.md)). If you can't run it, say so in the pull request.
- **Don't name a model in code or prompts.** Ask for a tier ([ADR-0011](docs/adr/0011-any-model-through-bedrock.md)).
- **Big decisions get an ADR** in [`docs/adr`](docs/adr/).
- **No secrets or personal information** in code, tests, documents or issues.

## Where things are
| Folder | What it holds |
|---|---|
| `packages/sf_core` | Work Items, artifacts and gate results |
| `packages/sf_core_sdk` | Provider interfaces, and the tests every provider must pass |
| `packages/sf_gate_engine` | Decides what happens at a gate |
| `packages/sf_agents` | Stage agents and their prompts |
| `packages/sf_evals` | Test cases for the agents, and the rules that judge them |
| `packages/sf_providers_local` | Fake model, Docker sandbox, SQLite records, Git workspace |
| `packages/sf_providers_agentcore` | AWS services: Bedrock models, agents in AgentCore Runtime, and traces in CloudWatch |
| `services/orchestrator` | The pipeline |
| `services/agent_runtime` | The agents as a service inside AgentCore Runtime |
| `services/api` | The HTTP API that the Console uses |
| `cli` | The `sf` command, and the background runs of the local Console |
| `console` | The web pages, in React and TypeScript |
| `policies` | Gate policies |
| `deploy/aws` | The CDK project. Its tests need [Node.js](https://nodejs.org/) 22+, and are skipped without it |

Contributions are under the [Apache License 2.0](LICENSE).
