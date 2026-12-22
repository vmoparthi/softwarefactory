# ADR-0011: Any model, through Amazon Bedrock's Converse API

- **Status:** Accepted
- **Date:** 2026-12-22
- **Changes:** the "Agents" row of [ADR-0005](0005-python-core-language.md) (Claude Agent SDK)

## Context
The design named Claude models and the Claude Agent SDK. The factory is open source and should work for any project, so its users must be able to choose the model. Models also change quickly.

## Decision
1. **The model is a setting.** Agents ask for a tier (`fast`, `balanced` or `deep`). A file maps each tier to a model id. No agent or prompt names a model.
2. **Amazon Bedrock comes first**, through its Converse API, which has the same request for every model that supports messages. Other providers can be added behind `ModelProvider`.
3. **The reply format goes into the instructions.** We don't use Bedrock's structured outputs or tool use for it:
   - not every model supports them;
   - structured outputs refuse number and length limits, and for most models more than 12 optional fields. Our formats have more.

   Our own check of every reply, with one repair call, works for all models.
4. **No agent SDK for now.** The stages make plain model calls. When agents need tools inside AgentCore Runtime, we choose an SDK that works with many models. Strands Agents is the first candidate, to be tested in the spike.
5. **Costs have a hard stop.** A run ends when it reaches its token limit. Calls that can't work, such as no access or a reply that was cut off, are not repeated.

## Consequences
- ✅ Users can switch models, or mix companies: one model writes and another reviews.
- ✅ Bedrock uses the AWS sign-in, so there is no extra API key to store.
- ⚠️ Models differ in how well they keep to a format. Evals must show which ones are good enough.
- ⚠️ Models that don't accept system prompts don't work.
- ⚠️ Prompt caching isn't used yet, because not every model supports it.

## Parked
**Amazon Bedrock Gateway and smart routing** ([announcement](https://aws.amazon.com/about-aws/whats-new/2026/12/amazon-bedrock-gateway-smart-routing-gated-preview/)) are in gated preview. The gateway adds spending limits in dollars, access control and fallback models. Smart routing picks a model for each request. Look at both again when they are generally available: they could replace our token limit and part of the tier settings.
