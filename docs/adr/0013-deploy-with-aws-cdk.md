# ADR-0013: Deploy the factory with AWS CDK in Python

- **Status:** Accepted
- **Date:** 2026-12-22
- **Changes:** the install options in [ADR-0006](0006-community-first-fully-open-source.md) (CloudFormation quick-start or Terraform module)

## Context
The design promised two ways to install the factory: CloudFormation and Terraform. Both describe the same resources, so every change would be written and tested twice. Nothing is built yet, so this is the time to choose one.

## Decision
1. **AWS CDK v2, in Python, is the only source** for the factory's own infrastructure. It lives in `deploy/aws/`.
2. **Two ways to install, from that one source:**
   - **`cdk deploy`**, for contributors and the first deployments;
   - **a CloudFormation quick-start** for users, made by CDK at each release. It needs no CDK or Node.js.
3. **No Terraform module for now.** We add one if users ask for it.
4. **This is only about the factory.** Cloud Packs still choose the tool for the apps that the factory builds, with OpenTofu/Terraform first ([01](../design/01-architecture.md)).

## What we checked
| Need | CDK support |
|---|---|
| AgentCore Runtime, Gateway, Memory, Policy | [Stable constructs](https://constructs.dev/packages/@aws-cdk/aws-bedrock-agentcore-alpha/v/2.279.0-alpha.0?lang=python) in `aws_cdk.aws_bedrockagentcore` |
| AgentCore Evaluations | CloudFormation has [evaluators and online evaluations](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/doc-history.html), so CDK can create them |
| Lambda durable functions | [`durable_config`](https://docs.aws.amazon.com/cdk/api/v2/docs/aws-cdk-lib.aws_lambda.DurableConfig.html) on a Lambda function |

This comes from the documentation. The spike confirms it with a real deployment.

## Consequences
- ✅ One language for the factory and its infrastructure, and one set of resources to test.
- ✅ Tests can check the generated template without an AWS account, for example that no role is too broad.
- ⚠️ CDK needs Node.js on the computer that runs it, also with Python.
- ⚠️ `cdk deploy` needs a one-time `cdk bootstrap` for each account and Region.
- ⚠️ By default, CDK templates expect files in the bootstrap bucket. The quick-start must get its code and images from a place that users can read. We design that with the installer in P2.
- ⚠️ Teams that allow only Terraform can't use our installer yet.
