# ADR-0005: Python as the core language

- **Status:** Accepted
- **Date:** 2026-12-19
- **Replaces:** the TypeScript recommendation in [01 §9](../design/01-architecture.md)

## Context
The design recommended a TypeScript monorepo, but that was never confirmed. The project is now **open source first** ([ADR-0006](0006-community-first-fully-open-source.md)), and its contributors and users are mostly platform, DevOps and AI engineers, groups where Python is the most common language. The components we depend on all have first‑class Python SDKs.

## Decision
**Python 3.12+** for all backend code: API, durable‑function pipelines and Lambda handlers, agents, Platform Core providers, Gate Engine, Context Engine, CLI, Pack SDK.

| Area | Choice |
|---|---|
| Packaging / monorepo | **uv** workspaces |
| API | **FastAPI** + **Pydantic v2** (Pydantic models also generate the JSON Schemas for artifacts, 07) |
| Workflows | **AWS Lambda durable execution SDK (Python)** ([ADR-0007](0007-orchestration-lambda-durable-functions.md)) |
| Agents | No agent SDK for now, and any model ([ADR-0011](0011-any-model-through-bedrock.md)). Was: Claude Agent SDK |
| AWS / AgentCore | boto3 and the AgentCore Python SDK, **only inside `agentcore` providers** |
| MCP tools and gateway | Official **MCP Python SDK** |
| Database | boto3 for DynamoDB, with Pydantic models ([ADR-0009](0009-dynamodb-records-and-ledger.md)) |
| Policy | Cedar via Python bindings (e.g. `cedarpy`); gate rules in plain Python (OPA was dropped in [ADR-0010](0010-four-stages-and-simpler-platform.md)) |
| CLI | Typer |
| Quality | ruff, pyright (strict on core packages), pytest |
| **Console (web UI)** | **TypeScript + React** (the only TypeScript part; uses a client generated from the API's OpenAPI spec) |

Provider interfaces (04 §4) are Python `Protocol` classes; the conformance suite is pytest.

## Consequences
- ✅ Matches the open source audience; AgentCore Runtime agents are naturally Python containers.
- ✅ One language for agents and platform; Pydantic gives typed schemas.
- ⚠️ Two languages overall (Python backend, TypeScript console).
- ⚠️ Durable‑function handler code must stay deterministic; enforce with lint rules and tests.
- ⚠️ Strict typing must be enforced in CI to keep large‑codebase safety.
