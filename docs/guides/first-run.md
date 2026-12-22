# Your first run with real AI models

`sf new` builds a small Python project with models in Amazon Bedrock. You approve every stage. To try the factory without AWS or costs, use `sf demo` instead (see the [README](../../README.md#quick-start)).

> This is new. It has been tested with prepared replies, not yet with real models. Start with something small.

## Before you start
| You need | Why |
|---|---|
| Git 2.41+, Python 3.12+ and [uv](https://docs.astral.sh/uv/) | To run the factory |
| [Docker](https://docs.docker.com/get-started/get-docker/), running | Generated tests only run in a sandbox. `sf new` stops without it |
| An AWS account with a payment method | AWS charges you for the models |
| [AWS CLI](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html) 2.32.0+ | To sign in |

## 1. Set a budget alert
Create a monthly cost budget with an email alert in [AWS Budgets](https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-managing-costs.html). It warns you, but doesn't stop anything, and AWS updates it only up to three times a day. The token limit in step 4 is what stops a run.

## 2. Sign in to AWS
```bash
aws login
```

Unless you sign in as the root user, `aws login` needs the AWS managed policy `SignInLocalDevelopmentAccess`. If your company uses IAM Identity Center, use `aws sso login` instead. For a named profile, set `AWS_PROFILE`. The factory uses the sign-in that is active, and never stores keys.

## 3. Check your permissions
Your AWS user or role needs this policy. Replace the wildcards with your models if you want it tighter.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "bedrock:InvokeModel",
      "Resource": [
        "arn:aws:bedrock:*::foundation-model/*",
        "arn:aws:bedrock:*:*:inference-profile/*"
      ]
    }
  ]
}
```

- **First use of a model from another company:** Bedrock subscribes your account to it. That needs `aws-marketplace:Subscribe`, `aws-marketplace:Unsubscribe` and `aws-marketplace:ViewSubscriptions`, once. Using the model also accepts its licence terms.
- **Some models need more,** such as a form about your use case. See [model access](https://docs.aws.amazon.com/bedrock/latest/userguide/model-access.html).
- Try each model once in the Bedrock console's playground. If it answers there, your account has access.

## 4. Choose the models
```bash
cp models.example.yaml models.yaml
```

Fill in a model id for each tier. Find them in the [model list](https://docs.aws.amazon.com/bedrock/latest/userguide/model-cards.html). Git ignores `models.yaml`.

| Setting | What it does |
|---|---|
| `balanced` | Writes the requirements and the code |
| `deep` | Writes the design and does the reviews. Another company's model makes the review more independent |
| `fast` | Not used yet, but it must be filled in |
| `region` | The AWS Region to call. Leave it out to use your profile's |
| `token_limit` | The run makes no more model calls after this many tokens, in and out. The default is 1,000,000 |
| `max_output_tokens` | Optional, per model. The longest reply it may give |

## 5. Run it
```bash
uv sync --all-packages
```

```bash
uv run sf new "A small library that turns text into a URL slug"
```

- At each gate you can approve, ask for changes, or send the work back.
- The project and its records go into `sf-project`. Use `--folder` for another place. The folder must be new or empty.
- Keep the terminal open. Closing it stops the run, and a stopped run can't be continued yet.
- Projects can use only Python's standard library and pytest.

To work in your browser instead, build the [Console](../../README.md#in-your-browser) and run `uv run sf console --models models.yaml`. Its projects go into `sf-console`.

Then see the time, tokens and result of every step:

```bash
uv run sf trace sf-project
```

## See the run in AgentCore Observability (optional)
Add `--cloudwatch` to `sf new` or `sf demo` to send the traces to your AWS account too. With `sf demo` you can test this without paying for models. CloudWatch charges for storing and indexing traces.

1. **Turn on Transaction Search,** once per account and Region. In the [CloudWatch console](https://console.aws.amazon.com/cloudwatch/), choose **Settings**, **Account**, **X-Ray traces**, then **Transaction Search**. Wait until **Ingest OpenTelemetry spans** shows **Enabled**. New traces can take ten minutes to appear. AWS has the [details](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/observability-get-started.html).
2. **Allow sending.** Your user or role needs `xray:PutTraceSegments` on resource `*`.
3. **Run it.** `sf demo` uses the Region of your AWS profile. `sf new` uses the one in `models.yaml`.

   ```bash
   uv run sf demo --yes --cloudwatch
   ```
4. **Look at it.** Open **AgentCore Observability** in the AgentCore console and choose `softwarefactory`. The session is the id that the command printed.

If AWS refuses, the run still finishes, and the command says why the traces were not sent.

## If something goes wrong
| Message | What to do |
|---|---|
| `Not signed in to AWS` or `ExpiredTokenException` | Sign in again (step 2) |
| `AWS isn't set up` | Set `region` in `models.yaml`, and check `AWS_PROFILE` |
| `AccessDeniedException` | Check step 3. After a first use, wait a few minutes and try again |
| `ValidationException` | Usually the model id. Some models work only with an [inference profile](https://docs.aws.amazon.com/bedrock/latest/userguide/inference-profiles-support.html) id |
| `The reply ... was cut off` | Set a higher `max_output_tokens`, or choose another model |
| `CloudWatch answered 403` | Check `xray:PutTraceSegments`, or sign in again |
| The token limit was reached | Ask for something smaller, or raise `token_limit` |

After a failure, start again with a new `--folder`.

## What leaves your computer
Your request, the documents and the code go to Amazon Bedrock in your AWS account. Records stay on your computer. So do traces, unless you use `--cloudwatch`. Traces hold no prompts, code or error messages, also in CloudWatch. The records do hold your request, the documents and your comments.
