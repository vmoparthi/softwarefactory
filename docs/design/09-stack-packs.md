# Software Factory — Stack Packs and the First Pack (Python/FastAPI) (v0.1 draft)

> Related: [01 §6 extensibility](01-architecture.md) · [01 §3a onboarding](01-architecture.md) · [04 Platform Core](04-platform-core.md) · [07 domain model](07-domain-model.md) · [roadmap](roadmap.md) · [ADR-0005 Python](../adr/0005-python-core-language.md)

## 1. What a Stack Pack is

The Platform Core knows nothing about any one language or framework. A **Stack Pack** is the plugin that teaches the factory **how to build one kind of project**, for example "Python APIs with FastAPI" or "React single‑page apps".

It answers the questions every agent and gate needs:

| Question | Answered by |
|---|---|
| What does a new project look like? | **Templates** (scaffold) |
| What tools does the sandbox need? | **Runtime image** |
| How do I install, build, lint, test, package? | **Commands** |
| How should code be written here? | **Conventions** (injected into agent context) |
| What does "good" look like at each gate? | **Review rubrics** (for the AI reviewer) |
| What can be checked automatically? | **Checks** (gate Layer 1) |
| How do I recognise this stack in an existing repo? | **Detection rules** (onboarding) |
| Which agent tools are relevant? | **Tool hints** (e.g. pytest runner, dependency auditor) |

A **Cloud Pack** is the matching plugin for *where* the project runs (AWS ECS, GCP Cloud Run…). A project uses **one Stack Pack per component** and **one or more Cloud Packs**.

```mermaid
flowchart LR
  subgraph Project
    SP[Stack Pack<br/>how to build it]
    CP[Cloud Pack<br/>where to run it]
    PP[Policy Pack<br/>rules to follow]
  end
  Core[Platform Core<br/>agents · gates · runtime · tools]
  SP --> Core
  CP --> Core
  PP --> Core
  Core --> Out[Working, deployed software]
```

---

## 2. The first Stack Pack: `stack-python-fastapi`

**Decision (2026‑12‑19):** the first Stack Pack is for **Python HTTP APIs built with FastAPI**.

**Why this one:**
- It's the same stack the factory itself is written in (ADR‑0005), so we **dogfood** it and know it deeply.
- APIs are the most common first project type and have clear, testable behaviour (good for gates and evals).
- The toolchain is fast and well defined: uv, ruff, pyright, pytest.
- It runs naturally as a container on AWS (ECS Fargate or Lambda), matching the first Cloud Pack.

**What it is used for in P1:** the walking skeleton runs Requirements → Design → Implementation for a FastAPI service. The pack supplies the scaffold, the sandbox image, the commands the Implementation agent runs, the conventions it follows and the rubrics the AI reviewer applies.

---

## 3. Pack contents (the contract)

```
stack-python-fastapi/
├─ pack.yaml                 # identity, version, compatibility, what it provides
├─ runtime/
│  └─ Dockerfile             # sandbox image: python 3.12, uv, git, ruff, pyright, pytest
├─ templates/
│  └─ service/               # copier template for a new FastAPI service
├─ commands.yaml             # install / build / lint / typecheck / test / coverage / package / run
├─ conventions.md            # coding standards → injected into agent context
├─ rubrics/
│  ├─ design.yaml            # what the AI reviewer checks at the Design gate
│  ├─ implementation.yaml    # … at the Implementation gate
│  └─ testing.yaml
├─ checks/
│  └─ checks.yaml            # deterministic gate checks (Layer 1)
├─ detect.yaml               # how onboarding recognises this stack in an existing repo
├─ tools.yaml                # tool hints for the Tool Gateway
└─ tests/
   └─ conformance/           # proves the pack works (run by `sf pack test`)
```

### 3.1 `pack.yaml`
```yaml
apiVersion: sf.dev/v1
kind: StackPack
name: stack-python-fastapi
version: 0.1.0
licence: Apache-2.0
publisher: softwarefactory            # signed with cosign on release
description: Python 3.12 HTTP APIs with FastAPI, Pydantic and SQLAlchemy
projectTypes: [api, worker]
compatibility:
  factory: ">=0.1,<0.2"
  cloudPacks: [cloud-aws-ecs, cloud-aws-lambda]   # known to work together
provides:
  runtimeImage: runtime/Dockerfile
  templates: { service: templates/service }
  commands: commands.yaml
  conventions: conventions.md
  rubrics: { design: rubrics/design.yaml, implementation: rubrics/implementation.yaml, testing: rubrics/testing.yaml }
  checks: checks/checks.yaml
  detect: detect.yaml
  tools: tools.yaml
```

### 3.2 `runtime/Dockerfile` (sandbox image)
Built on the factory base image (agent runtime + MCP client), adding: Python 3.12, **uv**, git, ruff, pyright, pytest, pip‑audit. The same image runs as an **AgentCore Runtime** session (`agentcore`), a Docker container (`local`) or a k8s pod (`oss`). Pushed to ECR (AWS) or GHCR (public).

### 3.3 `templates/service` (what a new project gets)
```
<service>/
├─ pyproject.toml          # uv project; ruff, pyright, pytest config
├─ src/<pkg>/
│  ├─ main.py              # FastAPI app factory, health endpoint
│  ├─ api/                 # routers
│  ├─ domain/              # business logic (no framework imports)
│  ├─ db/                  # SQLAlchemy models + Alembic migrations
│  └─ settings.py          # pydantic-settings; config from env, no secrets in code
├─ tests/  unit/  integration/
├─ Dockerfile              # production image (slim, non-root)
├─ .github/workflows/ci.yml   # optional, for brownfield-style CI
└─ README.md
```

### 3.4 `commands.yaml`
```yaml
install:    uv sync --frozen
lint:       ruff check . && ruff format --check .
typecheck:  pyright
test:       pytest -q --junitxml=reports/junit.xml
coverage:   pytest --cov=src --cov-report=xml:reports/coverage.xml
audit:      pip-audit --strict
package:    docker build -t {{image}} .        # delegated to CodeBuild/BuildKit by the Build tool
run:        uv run uvicorn {{pkg}}.main:app --port 8000
reports:                                         # where gates read results
  junit: reports/junit.xml
  coverage: reports/coverage.xml
```

### 3.5 `conventions.md` (excerpt)
- Layering: `api` → `domain` → `db`; the domain layer imports no FastAPI or SQLAlchemy.
- Every endpoint has request/response Pydantic models and an OpenAPI description.
- Errors use one error‑response model; no bare `except`.
- Database changes only through Alembic migrations (expand/contract style).
- Config through `settings.py`; secrets only by reference (never literals).
- Tests: unit tests for domain logic, integration tests per endpoint; one test per acceptance criterion, named after its id (`test_S_1_AC_1_...`).

### 3.6 `rubrics/implementation.yaml` (excerpt)
```yaml
gate: implementation
criteria:
  - id: correctness
    question: Does the change implement every linked acceptance criterion?
    weight: 0.3
    blocking_if_below: 0.7
  - id: layering
    question: Are api/domain/db boundaries respected?
    weight: 0.15
  - id: errors_and_validation
    question: Are inputs validated and errors handled consistently?
    weight: 0.15
  - id: tests
    question: Is each acceptance criterion covered by a meaningful test?
    weight: 0.2
    blocking_if_below: 0.6
  - id: security
    question: Any injection, authz gaps, secrets, unsafe deserialisation?
    weight: 0.2
    blocking_if_below: 0.8
min_score: 0.8
```

### 3.7 `checks/checks.yaml` (gate Layer 1)
```yaml
implementation:
  - { id: lint,      run: lint,      must: pass }
  - { id: types,     run: typecheck, must: pass }
  - { id: tests,     run: test,      must: pass }        # brownfield: no worse than baseline
  - { id: coverage,  run: coverage,  min: 80, on: changed_lines }
  - { id: audit,     run: audit,     must: pass }
  - { id: migration, rule: "changes under src/**/db/migrations require code.change.migration=true" }
design:
  - { id: openapi,   rule: "design.api_contract validates as OpenAPI 3.1" }
```

### 3.8 `detect.yaml` (onboarding)
```yaml
matchAll:
  - file: pyproject.toml
matchAny:
  - dependency: fastapi
  - import: "from fastapi import"
confidence: { strong: [dependency], weak: [import] }
overlayHints:                # differences recorded in the project's pack overlay
  - { detect: "poetry.lock",       set: { commands.install: "poetry install" } }
  - { detect: "requirements.txt",  set: { commands.install: "pip install -r requirements.txt" } }
  - { detect: "mypy.ini",          set: { commands.typecheck: "mypy ." } }
```

---

## 4. Where the pack plugs into the pipeline

```mermaid
flowchart TB
  subgraph Pack[stack-python-fastapi]
    T[templates]
    R[runtime image]
    C[commands]
    V[conventions]
    RB[rubrics]
    K[checks]
    D[detect]
  end

  ON[Onboarding: Discover/Configure] -.uses.-> D
  DES[Design stage] -.uses.-> V
  DES -.reviewed with.-> RB
  PLAN[Planning] -.uses.-> V
  IMP[Implementation agent] -.runs in.-> R
  IMP -.scaffolds from.-> T
  IMP -.runs.-> C
  IMP -.follows.-> V
  TST[Testing stage] -.runs.-> C
  G1[Gate Layer 1: automated] -.runs.-> K
  G2[Gate Layer 2: AI reviewer] -.scores with.-> RB
  BLD[Build stage] -.runs package.-> C

  CTX[Context Engine] -.injects.-> V
```

| Pipeline step | What it takes from the pack |
|---|---|
| Onboarding (existing repo) | `detect.yaml` to recognise the stack; `overlayHints` to adapt commands |
| Design | `conventions.md` in context; `rubrics/design.yaml` for the AI reviewer; OpenAPI check |
| Planning | Conventions (module layout) to split tasks and set `touches[]` |
| Implementation | Sandbox from `runtime/`; scaffold from `templates/` for new projects; `commands` to lint, type‑check and test; conventions in context |
| Gate Layer 1 | `checks.yaml` |
| Gate Layer 2 | `rubrics/*.yaml` |
| Testing | `commands.test` / `coverage`; test naming rule maps tests to acceptance criteria |
| Build | `commands.package` (run by the Build tool on CodeBuild/BuildKit) |

---

## 5. Lifecycle of a pack

```mermaid
flowchart LR
  A[Author: sf pack init] --> B[Develop: templates, commands, rubrics]
  B --> C[sf pack test: conformance suite]
  C --> D[Release: semver + cosign signature]
  D --> E[Registry: public or private]
  E --> F[Project pins version]
  F --> G[Upgrade = Work Item type 'upgrade', gated]
```

- **Conformance suite** (`sf pack test`): scaffolds a sample service from the template, runs every command in the runtime image, checks that reports appear where `commands.yaml` says, validates rubrics and checks against their schemas, and runs detection against fixture repos.
- **Pinning:** projects pin an exact pack version; a running pipeline keeps its version (07 §6).
- **Overlays:** a project can override parts of a pack (e.g. coverage threshold, install command) in its own `pack-overlay.yaml`. Onboarding generates one for existing repos. Overlays are versioned with the project and changes are gated.
- **Feedback ladder:** approved org rules can graduate into pack conventions, rubrics or checks (04 §3.13), released as a new pack version.
- **Security:** packs are signed; tools a pack asks for are declared and reviewed before install (06, T5).

---

## 6. The generic fallback pack: `stack-generic`

**Problem:** without a matching Stack Pack the factory couldn't help with a project, which conflicts with "build any project". **Solution:** a built‑in fallback pack used whenever no specific pack matches. It ships from P1.

| Part | How `stack-generic` provides it |
|---|---|
| Runtime image | A broad base image (common language runtimes, git, build essentials). The agent may install more tools inside its sandbox, within egress rules |
| Commands | **Discovered, not declared:** a Discovery agent reads the repo (README, Makefile, CI files, package manifests) and proposes install/build/lint/test commands. For new projects, the Design stage proposes them. **A human confirms them at the onboarding (or Design) gate** before they are used |
| Conventions | Extracted from the existing code (brownfield) or written by the Design stage (greenfield); confirmed by a human |
| Rubrics | Generic, language‑neutral rubrics (correctness, tests per acceptance criterion, security, readability) |
| Checks | Only stack‑neutral checks: confirmed build/test commands pass, secret scan, licence scan, diff size limits |
| Detection | Always matches, with the lowest priority |

**What stays the same:** the full pipeline, every gate, the AI reviewer and **human approval at every step**.

**What is weaker, and shown clearly:** fewer automated checks. Every review packet carries a banner "**Generic pack: limited automated checks**", and risk scoring treats these items as one level riskier, so in "human on exception" mode more items go to a person.

**Graduation:** once commands, conventions and checks have proven themselves on a project, `sf pack extract` turns them into a project overlay or a new Stack Pack draft, which can be published for others.

**Selection order:** project's pinned pack → best matching pack from detection → `stack-generic`.

---

## 7. What comes after the first pack
| Order | Pack | Why |
|---|---|---|
| 0 | `stack-generic` (fallback) | P1: any project works from day one, with fewer automated checks |
| 1 | `stack-python-fastapi` | P1: dogfooding, APIs |
| 2 | `stack-react-spa` (TypeScript) | P3: front ends for the APIs; same as our Console stack |
| 3 | `stack-node-api` or `stack-java-spring` | P3+: depends on community demand |
| — | Community packs | Built with the Pack SDK (P2) |
