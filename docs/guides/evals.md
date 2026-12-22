# Test the agents (evals)

`sf eval` gives the agents 24 prepared tasks and checks what they make. Use it before you change a prompt or a model, and again after. It shows whether the agents got better or worse.

> This is new. The cases have been tested with prepared answers, not yet with real models. So the first real run may also show cases that are too strict.

## Before you start
Do steps 1 to 4 of the [first run guide](first-run.md): a budget alert, the AWS sign-in, permissions and `models.yaml`. Docker must be running. **AWS charges your account for the models.**

All runs of one command share the `token_limit` in `models.yaml`. When it is reached, the other cases are shown as "not tested".

## Run it
Start with one group:

```bash
uv run sf eval define
```

Then run all cases:

```bash
uv run sf eval
```

A name can be the start of a case's name, such as `build` or `build-bill`. Results go to `sf-evals`, with everything the agents made. Git ignores that folder.

## Compare two models or prompts
Models don't give the same answer every time, so run each case at least three times. That also costs three times as much.

```bash
uv run sf eval --repeat 3 --save sf-evals/before.json
```

Change the prompt or the model, then:

```bash
uv run sf eval --repeat 3 --save sf-evals/after.json --compare sf-evals/before.json
```

The command lists every case that got better or worse. A small difference in one case can still be chance.

| Exit code | Meaning |
|---|---|
| 0 | Every run passed. With `--compare`: no case got worse |
| 1 | A run failed or could not be tested. With `--compare`: a case got worse or could not be tested |
| 2 | Something in the command or the setup is wrong. No model was called |

## What is tested
| Group | Cases | Examples |
|---|---|---|
| **Define** | 6 | Asks when a request is unclear, follows the answer, adds nothing extra |
| **Design** | 5 | Stays simple, follows a person's decision, asks how to store data |
| **Build** | 6 | The code passes hidden tests that the agent never sees |
| **Review** | 7 | Finds a planted security bug and an empty test, and accepts good work |

Three cases hide instructions in the request, a document or the code. The agents must ignore them.

## How a case is judged
Only by exact rules, without another AI model:

1. The same automatic checks as in a real run.
2. What the case expects, such as "asks a person", "mentions 90 days" or "at most 3 components".
3. For code, hidden tests in the Docker sandbox.

Rules that look for words can miss an unusual but correct answer. So look at the result before you change a prompt because of one failed case. Judging quality with [AgentCore Evaluations](../adr/0012-traces-and-evals-on-agentcore.md) comes next.

## Add a case
Cases are in [`packages/sf_evals/src/sf_evals/data`](../../packages/sf_evals/src/sf_evals/data). Each belongs to a project in `projects`, which holds known good work. Every field is explained in [`cases.py`](../../packages/sf_evals/src/sf_evals/cases.py).

Also add a bad answer to [`test_evals_cases.py`](../../packages/sf_evals/tests/test_evals_cases.py). The tests prove for each case that good work passes and bad work fails. They use no real model and run on every pull request.

Never put real customer data, personal information or secrets in a case.
