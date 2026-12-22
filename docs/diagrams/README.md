# Diagrams

Start with the overview. Each box in it has its own diagram below. Every picture has a `.drawio` file with the same name, which you can edit in [draw.io](https://app.diagrams.net).

## What runs today
![What runs today, on a laptop](runs-today.svg)

## Overview: the target design on AWS
![Software Factory on AWS](aws-architecture.svg)

The [project README](../../README.md#architecture) explains each number.

| Diagram | What it shows |
|---|---|
| [A request comes in](#a-request-comes-in) | How a request, alert or issue becomes a Work Item. |
| [The orchestrator](#the-orchestrator) | How one Work Item moves through the four stages. |
| [Stage 1: Define](#stage-1-define) | From an unclear request to approved requirements. |
| [Stage 2: Design](#stage-2-design) | From requirements to an approved architecture and task plan. |
| [Stage 3: Build](#stage-3-build) | From a task plan to merged code. |
| [Stage 4: Ship](#stage-4-ship) | From merged code to a running app. |
| [How an agent does the work](#how-an-agent-does-the-work) | What happens inside one agent run. |
| [The loop every stage runs](#the-loop-every-stage-runs) | Checks, retries and where a person decides. |
| [How the factory remembers and learns](#how-the-factory-remembers-and-learns) | How one correction becomes a lasting rule. |
| [Evals: testing the agents](#evals-testing-the-agents) | How a change to an agent is tested before it goes live. |

## A request comes in
How a request, alert or issue becomes a Work Item. Details: [10-intake-and-triggers](../design/10-intake-and-triggers.md).

![A request comes in](intake.svg)

## The orchestrator
How one Work Item moves through the four stages. Details: [04-platform-core](../design/04-platform-core.md).

![The orchestrator](orchestrator.svg)

## Stage 1: Define
From an unclear request to approved requirements. Details: [07-domain-model](../design/07-domain-model.md).

![Stage 1: Define](stage-define.svg)

## Stage 2: Design
From requirements to an approved architecture and task plan. Details: [07-domain-model](../design/07-domain-model.md).

![Stage 2: Design](stage-design.svg)

## Stage 3: Build
From a task plan to merged code. Details: [11-code-to-build](../design/11-code-to-build.md).

![Stage 3: Build](stage-build.svg)

## Stage 4: Ship
From merged code to a running app. Details: [12-solo-migrations-secrets](../design/12-solo-migrations-secrets.md).

![Stage 4: Ship](stage-ship.svg)

## How an agent does the work
What happens inside one agent run. Details: [04-platform-core](../design/04-platform-core.md).

![How an agent does the work](agent-work.svg)

## The loop every stage runs
Checks, retries and where a person decides. Details: [01-architecture](../design/01-architecture.md).

![The loop every stage runs](gate-loop.svg)

## How the factory remembers and learns
How one correction becomes a lasting rule. Details: [04-platform-core](../design/04-platform-core.md).

![How the factory remembers and learns](learning.svg)

## Evals: testing the agents
How a change to an agent is tested before it goes live. Details: [04-platform-core](../design/04-platform-core.md).

![Evals: testing the agents](evals.svg)
