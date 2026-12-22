# Try the agents in AgentCore Runtime

This deploys the Define and Design agents to your own AWS account, and gives them one idea to work on. It is a trial, not the factory: there are no gates, no Build stage and no stored records yet.

> This is new. Its template and image are tested, but it has not been deployed to a real account yet. Use an account for testing, not one with important things in it.

## What it creates
| In your account | Why |
|---|---|
| One AgentCore runtime | Runs the agents. It costs money only while a session is open |
| One IAM role | Lets the agents call the models in your `models.yaml`, write logs and send traces |
| One container image in Amazon ECR | Holds our code. It never contains your `models.yaml`, keys or other local files |

Only people and roles in your account with `bedrock-agentcore:InvokeAgentRuntime` can call the runtime.

## Before you start
1. Do steps 1 to 4 of the [first run guide](first-run.md): budget alert, sign-in, permissions and models. **Set `region` in `models.yaml`.** The agents are deployed there.
2. Install [Node.js](https://nodejs.org/) 22 or newer, which CDK needs, and start [Docker](https://docs.docker.com/get-started/get-docker/), which builds the image. The image is for ARM. On an Intel or AMD computer, Docker needs [emulation](https://docs.docker.com/build/building/multi-platform/#qemu).
3. To see traces, turn on Transaction Search as in [the first run guide](first-run.md#see-the-run-in-agentcore-observability-optional).

Your AWS user or role must be allowed to create IAM roles and CloudFormation stacks.

## 1. Deploy
From the root of the repo:

```bash
uv sync --all-packages
```

```bash
cd deploy/aws
```

Once per account and Region, let CDK create what it needs: a bucket, an image repository and some roles.

```bash
npx aws-cdk@2.1151.0 bootstrap
```

Look at what will be created. This changes nothing:

```bash
npx aws-cdk@2.1151.0 diff
```

```bash
npx aws-cdk@2.1151.0 deploy
```

CDK shows the permissions and asks before it creates them. At the end it prints `AgentsArn`.

## 2. Give the agents an idea
This calls your models, which costs money. Replace the ARN with yours:

```bash
uv run python -m sf_deploy_aws.trial AGENTS_ARN "A small library that turns text into a URL slug"
```

It prints the requirements, the design and the time each stage took. It also prints the Work Item id, which is the session id in AgentCore Observability.

Each stage must finish within 15 minutes, which is AgentCore's limit for one request. The `token_limit` applies to each stage separately.

## 3. Remove it
```bash
npx aws-cdk@2.1151.0 destroy
```

This removes the runtime and the role. These stay, and cost a little for storage:
- **Logs:** the log group whose name starts with `/aws/bedrock-agentcore/runtimes/`.
- **The image:** in the ECR repository whose name starts with `cdk-`.
- **What `bootstrap` created:** the CloudFormation stack `CDKToolkit`. Other CDK projects in the account may use it too.

## If something goes wrong
| Message | What to do |
|---|---|
| `Can't read .../models.yaml` | Copy `models.example.yaml` to `models.yaml` and fill it in |
| `This stack uses assets` or `has not been bootstrapped` | Run the `bootstrap` command |
| `Not signed in to AWS` | Sign in again |
| `AccessDeniedException` with a model name | Check that the model answers in the Bedrock playground. After changing `models.yaml`, deploy again |
| `RuntimeClientError` | The agents failed. The reason is in the runtime's log group in CloudWatch |
