# ADR-0012: Traces in AgentCore Observability, evals in AgentCore Evaluations

- **Status:** Accepted
- **Date:** 2026-12-22

## Context
Evals need to see what the agents did, and AWS can score that from traces. Until now, our traces stayed in a file on one computer. We also want evals before the factory runs on AWS.

## Decision
1. **Traces come first, evals build on them.** The factory sends its OpenTelemetry traces to Amazon CloudWatch, where AgentCore Observability shows them. This works from a laptop too.
2. **It is optional.** Nothing is sent without `--cloudwatch`. The local file always stays complete.
3. **Our own agents, no agent SDK.** AgentCore Evaluations reads [any agent](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/supported-frameworks-generic.html) that follows the OpenTelemetry conventions for generative AI. So:
   - the scope name is `opentelemetry.instrumentation.softwarefactory`;
   - each agent has an `invoke_agent` span, with its model calls inside;
   - `session.id` is the Work Item. Each run of it is one trace.
4. **Real runs send no content.** Traces hold no prompts, replies or code. Evaluations needs them to judge quality, so only our own test cases will send them. Doing that for real runs will be a separate setting, off by default.
5. **A small exporter instead of AWS's OpenTelemetry package.** AWS's package configures a whole process and changes other libraries. We need one signed request, in `sf_providers_agentcore`.
6. **Pull requests are checked with prepared answers only.** Evals with real models cost money and need an AWS sign-in, so a person starts them.

## Consequences
- ✅ One set of traces serves the laptop, AgentCore Observability and evals.
- ✅ If CloudWatch refuses or is offline, the run continues and says how many steps were not sent.
- ⚠️ AWS documents its own package for agents outside AgentCore. Ours sends the same format, but must be checked on a real account.
- ⚠️ Steps go to the shared `aws/spans` log group. The test cases will contain prompts, so decide then whether they need a log group of their own.
